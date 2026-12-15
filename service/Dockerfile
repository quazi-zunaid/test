FROM python:3.12-slim
WORKDIR /app/service
COPY service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY service/ .
COPY contracts/ /app/contracts/
CMD ["uvicorn","app.main:app","--host","0.0.0.0"]
