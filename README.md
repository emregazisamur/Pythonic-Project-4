# Game Sales Hunter & Steam Catalog Analytics (COE203 Project 4)

## Project Architecture

    Pythonic-Project-4/
    ├── cleaning.py             # 15-step vectorized data cleaning & quarantine pipeline
    ├── dashboard.py            # Streamlit web UI (Analytics, Pipeline Audit, Live Wishlist)
    ├── parquet_loader.py       # Column-pruned & row-filtered Parquet slicing utilities
    ├── cli.py                  # Interactive & subcommand CLI for live deal tracking
    ├── models.py               # Domain dataclasses, Money (__add__), User encapsulation
    ├── database.py             # Psycopg v3 PostgresRepository & offline InMemoryRepository
    ├── sources.py              # CheapShark, Steam Store, FX (JSON/XML), & Web Scraper clients
    ├── rules.py                # 7 Strategy-pattern discount & budget evaluation rules
    ├── notifiers.py            # Notifier ABC, TelegramNotifier (auto-link), ConsoleNotifier
    ├── schema.sql              # PostgreSQL DDL (tables, constraints, indexes, views)
    ├── CLEANING_REPORT.md      # Auto-generated step-by-step data quality audit report
    ├── data/
    │   ├── raw/games.csv       # Raw input dataset (git-ignored)
    │   └── processed/          # cleaned_games.parquet & quarantined_games.csv (git-ignored)
    └── tests/
        ├── test_core.py        # Business rules, multi-cycle alerting, & OOP unit tests
        └── test_cleaning.py    # 15-step pipeline, row accounting, & Parquet tests

---

## Quick Start (For Evaluation)

### 1. Install Dependencies

    python -m venv .venv
    # Windows:
    .venv\Scripts\activate
    # macOS / Linux:
    source .venv/bin/activate

    pip install -r requirements.txt

### 2. Run Automated Tests (No Database or `.env` Required)

All data-cleaning stages, row-reconciliation assertions, business rules, and OOP invariants can be verified immediately without configuring PostgreSQL:

    python -m pytest -v

### 3. Run the 15-Step Data Cleaning Pipeline

Place the raw dataset at `data/raw/games.csv` and run the cleaning pipeline to produce `data/processed/cleaned_games.parquet`, `data/processed/quarantined_games.csv`, and an updated `CLEANING_REPORT.md`:

    python cleaning.py

### 4. Launch the Streamlit Analytics Dashboard

Open the interactive web dashboard (5 analytical visualizations, pipeline quarantine audit, and live PostgreSQL wishlist view):

    streamlit run dashboard.py

---

## Live Deal Tracker & PostgreSQL Setup (Optional)

### 1. Configure Environment Variables

Copy `.env.example` to `.env` and provide any PostgreSQL connection URI (local PostgreSQL or Neon):

    cp .env.example .env

Initialize the schema and load the storefront catalog in one command:

    python cli.py init-db

### 2. CLI Usage

Launch the interactive menu with no arguments:

    python cli.py

Or run direct subcommands:

    # Register a user (links Telegram chat_id automatically, or pass --chat-id <id>)
    python cli.py register --name Alice --budget 5000

    # Add a game to the wishlist (supports typo suggestions)
    python cli.py add "Hades" --target 10.00

    # Fetch current prices, evaluate rules, and send alerts (--console skips Telegram)
    python cli.py check --console

    # Start periodic background monitoring (interval in minutes)
    python cli.py watch --interval 15 --console

    # View formatted wishlist report with live USD -> TRY conversion
    python cli.py report