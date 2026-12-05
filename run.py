"""Start the clinic app (Stage 1).

Run from the clinic/ folder:
    python run.py
Then open http://127.0.0.1:5000
"""
from clinic_app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=False)
