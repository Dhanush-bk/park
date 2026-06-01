# ParkMate

A small parking management app for two wheeler and four wheeler vehicles.

## Features

- Check in vehicles with automatic slot allocation.
- Separate capacity and billing rules for two wheelers and four wheelers.
- Check out vehicles and generate a receipt.
- Live dashboard for occupied slots, available slots, and total revenue.
- SQLite persistence through a Python Flask backend.

## Run

```bash
python3 app.py
```

Open `http://127.0.0.1:5001`.

## Test

```bash
python3 -m unittest discover -s tests
```
