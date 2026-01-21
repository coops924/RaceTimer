from flask import Flask, render_template, request, jsonify, url_for, session, redirect
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import socket
import pandas as pd
import os
import json
import secrets
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

app = Flask(__name__, static_folder='static')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///race.db'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
app.config['UPLOAD_FOLDER'] = 'uploads'
app.config['SECRET_KEY'] = secrets.token_hex(16)  # For session management
db = SQLAlchemy(app)

# Add rate limiting only for non-critical routes
limiter = Limiter(
    app=app,
    key_func=get_remote_address,
    default_limits=["1000 per minute"],  # Very permissive default
    storage_uri="memory://"
)

# Core race functionality remains unlimited
# - /api/lap
# - /api/riders
# - /api/riders/<id>/laps
# - Main timer page

# Ensure folders exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.join(app.root_path, 'static', 'css'), exist_ok=True)

# Models
class Rider(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.Integer, unique=True, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    name = db.Column(db.String(100))
    laps = db.Column(db.Integer, default=0)
    last_lap_time = db.Column(db.DateTime, nullable=True)
    lap_records = db.relationship('LapRecord', backref='rider', lazy=True)
    laps_detail = db.relationship('Lap', backref='rider', lazy=True, order_by='Lap.lap_number')

    def to_dict(self):
        return {
            'id': self.id,
            'number': self.number,
            'category': self.category,
            'name': self.name,
            'laps': self.laps,
            'last_lap_time': self.last_lap_time.isoformat() if self.last_lap_time else None,
            'lap_times': [lap.to_dict() for lap in self.laps_detail]
        }

class LapRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'), nullable=False)
    recorded_by = db.Column(db.String(100), nullable=False)  # User's email
    timestamp = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'rider_id': self.rider_id,
            'recorded_by': self.recorded_by,
            'timestamp': self.timestamp.isoformat()
        }

class Lap(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    rider_id = db.Column(db.Integer, db.ForeignKey('rider.id'), nullable=False)
    lap_number = db.Column(db.Integer, nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False)
    recorded_by = db.Column(db.String(100), nullable=False)  # User's email
    
    def to_dict(self):
        return {
            'id': self.id,
            'lap_number': self.lap_number,
            'timestamp': self.timestamp.isoformat(),
            'recorded_by': self.recorded_by
        }

# Routes
@app.route('/login', methods=['POST'])
@limiter.limit("20 per minute")
def login():
    name = request.json.get('name')
    if not name:
        return jsonify({'error': 'Name is required'}), 400
    session['user_name'] = name
    return jsonify({'message': 'Logged in successfully'})

@app.route('/logout', methods=['POST'])
def logout():
    session.pop('user_name', None)
    return jsonify({'message': 'Logged out successfully'})

@app.route('/api/current-user')
def current_user():
    return jsonify({'name': session.get('user_name')})

@app.route('/')
def index():
    if 'user_name' not in session:
        return render_template('login.html')
    return render_template('index.html')

@app.route('/api/lap-history', methods=['GET'])
def get_lap_history():
    rider_id = request.args.get('rider_id')
    email = request.args.get('email')
    
    query = LapRecord.query
    if rider_id:
        query = query.filter_by(rider_id=rider_id)
    if email:
        query = query.filter_by(recorded_by=email)
    
    records = query.order_by(LapRecord.timestamp.desc()).all()
    return jsonify([record.to_dict() for record in records])

# Modified record_lap route to include user tracking
@app.route('/api/lap', methods=['POST'])
def record_lap():
    if 'user_name' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    data = request.json
    number = data.get('number')
    
    # Validate number is within 2-digit range
    if not isinstance(number, int) or number < 0 or number > 99:
        return jsonify({'error': 'Invalid rider number. Must be between 0-99'}), 400
    
    rider = Rider.query.filter_by(number=number).first()
    if not rider:
        return jsonify({'error': 'Rider not found'}), 404
    
    # Check minimum lap time (60 seconds)
    MIN_LAP_TIME = 60  # seconds
    if rider.last_lap_time:
        time_since_last_lap = (datetime.utcnow() - rider.last_lap_time).total_seconds()
        if time_since_last_lap < MIN_LAP_TIME:
            return jsonify({
                'error': 'Lap ignored - too soon after last lap',
                'details': {
                    'last_lap': rider.last_lap_time.isoformat(),
                    'time_since_last': int(time_since_last_lap),
                    'minimum_wait': MIN_LAP_TIME - int(time_since_last_lap)
                }
            }), 429  # 429 Too Many Requests
    
    try:
        # Create new lap record
        new_lap = Lap(
            rider_id=rider.id,
            lap_number=rider.laps + 1,
            timestamp=datetime.utcnow(),
            recorded_by=session['user_name']
        )
        
        # Update rider's lap count and last lap time
        rider.laps += 1
        rider.last_lap_time = new_lap.timestamp
        
        db.session.add(new_lap)
        db.session.commit()
        
        return jsonify(rider.to_dict())
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400

@app.route('/api/riders', methods=['GET'])
def get_riders():
    category = request.args.get('category')
    if category:
        # Case-insensitive category filter
        riders = Rider.query.filter(
            db.func.lower(Rider.category) == db.func.lower(category)
        ).order_by(Rider.laps.desc()).all()
    else:
        riders = Rider.query.order_by(Rider.laps.desc()).all()
    return jsonify([rider.to_dict() for rider in riders])

@app.route('/api/import-riders', methods=['POST'])
@limiter.limit("30 per minute")
def import_riders():
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not file.filename.endswith(('.csv', '.xlsx', '.xls')):
        return jsonify({'error': 'Invalid file type. Please upload CSV or Excel file'}), 400

    try:
        # Read the file
        if file.filename.endswith('.csv'):
            df = pd.read_csv(file)
        else:
            df = pd.read_excel(file)

        print("Columns found in file:", df.columns.tolist())  # Debug print
        
        # Map the columns to our expected format
        column_mapping = {
            'NAME': 'name',      # Column A
            'CATEGORY': 'category',  # Column E
            'BIB': 'number'      # Column G
        }
        
        # Check if required columns exist (case-insensitive)
        df.columns = [col.upper() for col in df.columns]  # Convert all columns to uppercase
        missing_columns = [col for col in column_mapping.keys() if col not in df.columns]
        if missing_columns:
            return jsonify({'error': f'Missing required columns: {", ".join(missing_columns)}'}), 400
        
        df = df.rename(columns=column_mapping)
        print("Data sample:", df.head().to_dict('records'))  # Debug print

        # Clear existing riders if requested
        if request.form.get('clear_existing') == 'true':
            Rider.query.delete()

        # Import riders
        success_count = 0
        errors = []
        
        valid_categories = ["MEN'S", "WOMEN'S", "17 & UNDER"]  # Define valid categories in uppercase
        
        for index, row in df.iterrows():
            try:
                # Skip empty rows or header rows
                if pd.isna(row['name']) or str(row['name']).strip().upper() == 'NAME':
                    continue

                name = str(row['name']).strip()
                category = str(row['category']).strip() if not pd.isna(row['category']) else None

                # Validate BIB number
                if pd.isna(row['number']):
                    errors.append(f'Missing BIB number for rider: {name}')
                    continue

                try:
                    number = int(float(row['number']))
                    # Validate number is within 2-digit range
                    if number < 0 or number > 99:
                        errors.append(f'Invalid BIB number for rider {name}: {number}. Must be between 0-99')
                        continue
                except (ValueError, TypeError):
                    errors.append(f'Invalid BIB number format for rider {name}: {row["number"]}')
                    continue

                print(f"Processing rider: {name}, Category: {category}, Number: {number}")  # Debug print
                
                # Validate and standardize category (case-insensitive)
                if not category or category.upper() not in valid_categories:
                    errors.append(f'Invalid category for rider {name} ({number}): {category}. Must be one of: Men\'s, Women\'s, 17 & under')
                    continue

                # Standardize category format
                if category.upper() == "MEN'S":
                    category = "Men's"
                elif category.upper() == "WOMEN'S":
                    category = "Women's"
                elif category.upper() == "17 & UNDER":
                    category = "17 & under"

                # Check if rider already exists
                existing_rider = Rider.query.filter_by(number=number).first()
                if existing_rider:
                    errors.append(f'Rider number {number} ({name}) already exists')
                    continue

                rider = Rider(
                    number=number,
                    category=category,
                    name=name
                )
                db.session.add(rider)
                success_count += 1
            
            except Exception as e:
                errors.append(f'Error processing rider {row.get("name", "Unknown")}: {str(e)}')

        db.session.commit()
        
        return jsonify({
            'message': f'Successfully imported {success_count} riders',
            'errors': errors if errors else None
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({'error': f'Error processing file: {str(e)}'}), 400

@app.route('/api/riders/<int:rider_id>', methods=['PUT'])
def update_rider(rider_id):
    rider = Rider.query.get_or_404(rider_id)
    data = request.json
    
    if 'number' in data:
        # Validate number is within 2-digit range
        if not isinstance(data['number'], int) or data['number'] < 0 or data['number'] > 99:
            return jsonify({'error': 'Invalid rider number. Must be between 0-99'}), 400
        
        if data['number'] != rider.number:
            # Check if new number conflicts with existing rider
            existing = Rider.query.filter_by(number=data['number']).first()
            if existing and existing.id != rider_id:
                return jsonify({'error': 'Rider number already exists'}), 400
            rider.number = data['number']
    
    if 'category' in data:
        if data['category'] not in ["Men's", "Women's", "17 & under"]:
            return jsonify({'error': 'Invalid category'}), 400
        rider.category = data['category']
    
    if 'name' in data:
        rider.name = data['name']
    
    if 'laps' in data:
        rider.laps = max(0, int(data['laps']))  # Ensure laps isn't negative

    try:
        db.session.commit()
        return jsonify(rider.to_dict())
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400

@app.route('/api/riders/<int:rider_id>', methods=['DELETE'])
def delete_rider(rider_id):
    rider = Rider.query.get_or_404(rider_id)
    try:
        db.session.delete(rider)
        db.session.commit()
        return jsonify({'message': 'Rider deleted successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400

@app.route('/api/export', methods=['GET'])
def export_data():
    category = request.args.get('category')
    riders = Rider.query.filter_by(category=category).all() if category else Rider.query.all()
    
    data = []
    for rider in riders:
        rider_data = rider.to_dict()
        # Convert datetime to string for JSON serialization
        if rider_data['last_lap_time']:
            rider_data['last_lap_time'] = datetime.fromisoformat(rider_data['last_lap_time']).strftime('%Y-%m-%d %H:%M:%S')
        data.append(rider_data)
    
    return jsonify(data)

@app.route('/api/clear-data', methods=['POST'])
@limiter.limit("30 per minute")
def clear_data():
    category = request.json.get('category')
    try:
        if category:
            # Get riders in category
            riders = Rider.query.filter_by(category=category).all()
            rider_ids = [r.id for r in riders]
            
            # Delete their laps and records
            if rider_ids:
                Lap.query.filter(Lap.rider_id.in_(rider_ids)).delete()
                LapRecord.query.filter(LapRecord.rider_id.in_(rider_ids)).delete()
            
            # Delete the riders
            Rider.query.filter_by(category=category).delete()
        else:
            # Clear all laps and records first (due to foreign key constraints)
            Lap.query.delete()
            LapRecord.query.delete()
            Rider.query.delete()
            
        db.session.commit()
        return jsonify({'message': 'Data cleared successfully'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400

def get_local_ip():
    try:
        # Get local IP address
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"

@app.route('/riders')
def riders():
    if 'user_name' not in session:
        return render_template('login.html')
    return render_template('riders.html')

@app.route('/admin')
@limiter.limit("20 per minute")
def admin():
    if 'user_name' not in session:
        return render_template('login.html')
    return render_template('admin.html')

@app.route('/api/riders', methods=['POST'])
def create_rider():
    if 'user_name' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    data = request.json
    try:
        # Validate required fields
        if not all(key in data for key in ['number', 'category']):
            return jsonify({'error': 'Number and category are required'}), 400
        
        # Validate number is within 2-digit range
        if not isinstance(data['number'], int) or data['number'] < 0 or data['number'] > 99:
            return jsonify({'error': 'Invalid rider number. Must be between 0-99'}), 400
        
        # Check if number already exists
        existing = Rider.query.filter_by(number=data['number']).first()
        if existing:
            return jsonify({'error': 'Rider number already exists'}), 400
        
        # Create new rider
        rider = Rider(
            number=data['number'],
            category=data['category'],
            name=data.get('name'),
            laps=data.get('laps', 0)
        )
        
        # Handle last_lap_time if provided
        if data.get('last_lap_time'):
            try:
                rider.last_lap_time = datetime.fromisoformat(data['last_lap_time'])
            except ValueError:
                return jsonify({'error': 'Invalid last lap time format'}), 400
        
        db.session.add(rider)
        db.session.commit()
        return jsonify(rider.to_dict())
    
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400

@app.route('/api/riders/<int:rider_id>/laps', methods=['GET', 'POST'])
def manage_rider_laps(rider_id):
    if 'user_name' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    rider = Rider.query.get_or_404(rider_id)
    
    if request.method == 'GET':
        return jsonify([lap.to_dict() for lap in rider.laps_detail])
    
    # POST method - add new lap
    data = request.json
    try:
        # Create new lap
        lap = Lap(
            rider_id=rider.id,
            lap_number=data.get('lap_number', rider.laps + 1),
            timestamp=datetime.fromisoformat(data['timestamp']) if data.get('timestamp') else datetime.utcnow(),
            recorded_by=session['user_name']
        )
        
        # Update rider's lap count and last lap time
        rider.laps = max(rider.laps, lap.lap_number)
        rider.last_lap_time = lap.timestamp
        
        db.session.add(lap)
        db.session.commit()
        
        return jsonify(lap.to_dict())
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400

@app.route('/api/laps/<int:lap_id>', methods=['PUT', 'DELETE'])
def manage_lap(lap_id):
    if 'user_name' not in session:
        return jsonify({'error': 'Not logged in'}), 401
    
    lap = Lap.query.get_or_404(lap_id)
    
    if request.method == 'DELETE':
        try:
            rider = lap.rider
            db.session.delete(lap)
            # Update rider's lap count
            rider.laps = len(rider.laps_detail) - 1
            if rider.laps > 0:
                rider.last_lap_time = rider.laps_detail[-1].timestamp if rider.laps_detail else None
            else:
                rider.last_lap_time = None
            db.session.commit()
            return '', 204
        except Exception as e:
            db.session.rollback()
            return jsonify({'error': str(e)}), 400
    
    # PUT method - update lap
    data = request.json
    try:
        if 'timestamp' in data:
            lap.timestamp = datetime.fromisoformat(data['timestamp'])
        if 'lap_number' in data:
            lap.lap_number = data['lap_number']
        
        # Update rider's last lap time if this is their latest lap
        rider = lap.rider
        if rider.laps == lap.lap_number:
            rider.last_lap_time = lap.timestamp
        
        db.session.commit()
        return jsonify(lap.to_dict())
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 400

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    
    host = get_local_ip()
    print(f"\n* Running on http://{host}:8060/")
    print("* Share this URL with devices on the same network to access the timer")
    app.run(host='0.0.0.0', port=8060, debug=True) 