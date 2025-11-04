# SHAW AI Backend Service

This is the backend service for the SHAW AI application, handling chat functionality for different subjects.

## Features

- RESTful API for chat functionality
- Support for multiple subjects (Math, English, Chemistry)
- User authentication and authorization
- Chat history storage
- Real-time communication (to be implemented)

## Setup

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd backend
   ```

2. **Create a virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   - Copy `.env.example` to `.env`
   - Update the values in `.env` with your configuration

5. **Run the application**
   ```bash
   uvicorn main:app --reload
   ```

   The API will be available at `http://localhost:8000`

## API Documentation

Once the server is running, you can access the interactive API documentation at:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Project Structure

```
backend/
├── .env                    # Environment variables
├── requirements.txt        # Python dependencies
├── main.py                # Main application file
├── README.md              # This file
└── .gitignore             # Git ignore file
```

## Development

### Running Tests
```bash
# Install test dependencies
pip install -r requirements-test.txt

# Run tests
pytest
```

### Code Style
This project uses `black` for code formatting and `flake8` for linting.

```bash
# Format code
black .

# Lint code
flake8
```

## Deployment

For production deployment, consider using:
- Gunicorn with Uvicorn workers
- Nginx as a reverse proxy
- PostgreSQL for database
- Redis for caching (optional)
