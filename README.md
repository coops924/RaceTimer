# Race Timer App

A real-time race timing application designed for mountain bike races, built with Flask and modern web technologies. Perfect for tracking multiple riders across different categories with instant lap time recording and live standings.

## Features

- **Multi-User Support**
  - Email-based login system
  - Multiple timers can record laps simultaneously
  - Track who recorded each lap

- **Real-Time Race Tracking**
  - Live standings update every 3 seconds
  - Quick entry system for fast lap recording
  - Duplicate lap prevention (60-second minimum between laps)
  - Mobile-optimized interface

- **Category Management**
  - Separate standings for each category:
    - Men's
    - Women's
    - 17 & under
  - Sort riders by lap count within categories

- **Rider Management**
  - Bulk import riders from CSV
  - Individual rider addition/editing
  - Track rider numbers, names, and categories
  - View complete lap history

- **Data Management**
  - Export race data by category
  - Clear data by category
  - View lap history with recorder tracking

## Setup

1. **Clone the Repository**
   ```bash
   git clone [repository-url]
   cd race-timing
   ```

2. **Create Virtual Environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the Application**
   ```bash
   python app.py
   ```
   The app will be available at `http://localhost:8060`

## CSV Import Format

To import riders, prepare a CSV file with the following columns:
- Column A: `NAME` - Rider's full name
- Column E: `CATEGORY` - Must be one of: "Men's", "Women's", "17 & under"
- Column G: `BIB` - Unique rider number (required)

Example:
```csv
NAME,,,,,CATEGORY,,BIB
John Doe,,,,,Men's,,101
Jane Smith,,,,,Women's,,102
```

## Usage

1. **Login**
   - Access the app and enter your email
   - Multiple users can log in simultaneously

2. **Import Riders**
   - Go to Admin page
   - Upload CSV file with rider information
   - Or add riders individually

3. **Record Laps**
   - Enter 3-digit rider numbers in the quick entry field
   - Numbers auto-submit when 3 digits are entered
   - View live standings by category

4. **View Results**
   - Main page shows live standings by category
   - Riders sorted by lap count
   - Times shown in local timezone

5. **Export Data**
   - Use Admin panel to export results
   - Filter exports by category
   - Download as CSV

## Development

Built with:
- Flask (Python web framework)
- SQLite (Database)
- Bootstrap 5 (UI framework)
- Modern JavaScript (No frameworks)

## License

MIT License - Feel free to use and modify as needed. 