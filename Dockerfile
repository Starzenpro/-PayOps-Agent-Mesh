FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir streamlit pandas requests

COPY dashboard/ dashboard/

EXPOSE 8501

CMD ["streamlit", "run", "dashboard/dashboard_app.py", "--server.address=0.0.0.0"]
