# CashUp

A web-based application for capturing daily staff cash-ups, replacing manual Excel sheets with a structured, validated system.

## Features

- **Staff Management**: Add and manage staff members with active/inactive status
- **Cash-Up Entry**: Excel-style table interface for entering multiple cash-ups at once
- **Automatic Tip Calculation**: Gross tip = Cash + Credit Card − Turnover. Tip-outs from waiter tips: 5% CC commission, 15% combined runner/bar/kitchen pool; waiter keeps 80%.
- **Real-time Validation**: Frontend and backend validation with error highlighting
- **Cash-Up History**: View and filter historical cash-ups by date and staff member
- **Responsive Design**: Bootstrap 5 styling with mobile-friendly interface

## Tech Stack

- **Backend**: Flask (Python)
- **Frontend**: Bootstrap 5 (HTML templates)
- **Database**: SQLite with SQLAlchemy ORM
- **JavaScript**: Vanilla JS for calculations and validation

## Installation

1. **Navigate to the project directory**:
   ```bash
   cd C:\Users\shero\cashup
   ```

2. **Create a virtual environment** (recommended):
   ```bash
   python -m venv venv
   ```

3. **Activate the virtual environment**:
   ```bash
   venv\Scripts\activate
   ```

4. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

5. **Run the application**:
   ```bash
   python run.py
   ```

6. **Access the application**:
   Open your browser and navigate to `http://localhost:5000`

## Usage

### Adding Staff Members

1. Navigate to **Staff** in the navigation menu
2. Click **Add Staff Member**
3. Enter the staff member's full name
4. Check/uncheck the "Active" checkbox
5. Click **Add Staff Member**

### Creating Cash-Ups

1. Navigate to **New Cash-Up** in the navigation menu
2. Select the date for the cash-up
3. For each staff member:
   - Select the staff member from the dropdown
   - Enter the turnover amount
   - Enter the credit card total
   - Tip amount, CC commission (5%), and combined tips (15%) calculate automatically from waiter tips
4. Click **Add Row** to add more entries
5. Click **Save Cash-Ups** to save all entries

### Tip Rules

- **Gross tip** = Cash + Credit Card − Turnover
- **CC commission** = 5% of gross tip (shown in the CC Commission block)
- **Combined tips** (runner / bar / kitchen) = 15% of gross tip into one shared pool
- **Waiter tip** = remaining 80% of gross tip
- Cash and credit card are both tenders against turnover
- Box office tips and breakages are no longer used
- No per-person tip splitting — combined tips stay as one pool

### Viewing Cash-Up History

1. Navigate to **View Cash-Ups** in the navigation menu
2. Use the filters to:
   - Filter by date
   - Filter by staff member
3. View the table with all matching cash-ups
4. Totals are displayed at the bottom of the table

## Validation Rules

- Turnover must be ≥ 0
- Credit card amount must be ≥ 0
- Credit card amount cannot exceed turnover
- Staff member must be selected
- All values must be numeric
- Negative tips are highlighted as errors

## Project Structure

```
cashup/
├── cashup/
│   ├── __init__.py          # Flask app factory
│   ├── models.py            # Database models (Staff, CashUp)
│   ├── routes.py            # Flask routes and views
│   └── templates/
│       ├── base.html        # Base template with navigation
│       ├── staff/
│       │   ├── list.html    # Staff list view
│       │   └── add.html     # Add staff form
│       └── cashup/
│           ├── new.html     # Cash-up entry form
│           └── list.html    # Cash-up history view
├── run.py                   # Application entry point
├── requirements.txt         # Python dependencies
└── README.md                # This file
```

## Database

The application uses SQLite by default. The database file (`cashup.db`) will be created automatically in the project root when you first run the application.

### Tables

- **staff**: Staff member information
- **cashup**: Cash-up records linked to staff members

### Voice stock taking

Walk a location with a phone: **Inventory → Stock Takes → Start Stock Take → Voice Count**.

Tap the microphone, say something like “Castle Lite, 48 bottles”, tap again to stop. Unique catalogue matches save immediately (with undo). Ambiguous names (for example several Cokes) ask you to pick. Manual entry always works, including when speech is not configured.

Counts still live on the existing stock take (one line per item). Confirming the take from **Review** updates stock levels as before.

Spoken names: add aliases and case/crate sizes on **Recipes → Items → Edit item**. The parser never invents pack sizes.

**Voice configuration (optional)** — put these in a `.env` file in the project root (not committed):

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Enables cloud transcription (Whisper) and optional LLM parse fallback |
| `OPENAI_TRANSCRIBE_MODEL` | Default `whisper-1` |
| `OPENAI_PARSE_MODEL` | Default `gpt-4o-mini`, used only when the built-in phrase parser is unsure |
| `OPENAI_TRANSCRIBE_LANGUAGE` | Default `en` |

Without an API key, type a sentence into the transcript box or enter quantities by hand. Disable voice by removing `OPENAI_API_KEY`.

Microphone recording needs a secure context (localhost or HTTPS). Recordings are capped at 8 MB.

Run the stock-taking tests:

```
python -m unittest tests.test_voice_stock
```

## Future Enhancements (Out of Scope)

- Excel import/export
- Role-based permissions
- Daily totals and summaries
- Audit logs
- PDF cash-up reports
- Integration with POS data

## License

This project is for internal use.
























