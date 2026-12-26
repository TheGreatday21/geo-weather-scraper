FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONPATH=/app

# Runs the CLI collection pipeline. The Tkinter desktop GUI (gui_app/app.py) requires a host display.
CMD ["python", "main.py"]
