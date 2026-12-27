# Tomato Live Backend

FastAPI backend for the **Tomato Live** application, covering authentication, rider dispatch, payments, evaluation, and AI-assisted support.

## Features Status
- [x] User authentication (`auth.py`)
- [x] Database models & table setup (`database.py`, `models.py`, `create_tables.py`)
- [x] Redis client & caching (`redis_client.py`)
- [x] Order dispatch & rider management (`dispatch.py`, `riders.py`)
- [x] Payment workflows (`payments.py`)
- [x] AI support & evaluation endpoints (`ai_support.py`, `evaluation.py`)
- [x] Automated test scripts (`tests/`, `test_db.py`, `test_payment.py`)
- [ ] Live cloud deployment (in progress)

## Prerequisites
- Python 3.11+
- PostgreSQL
- Redis

## Setup & Installation

1. **Clone the repository**
   ```bash
   git clone [https://github.com/afreenshaik0211/tomato-live-backend.git](https://github.com/afreenshaik0211/tomato-live-backend.git)
   cd tomato-live-backend
