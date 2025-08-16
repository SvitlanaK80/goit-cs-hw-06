
FROM python:3.10-slim

WORKDIR /app

# Копіюємо файли проєкту у контейнер
COPY . .

RUN if [ -f requirements.txt ]; then pip install --no-cache-dir -r requirements.txt; fi

RUN pip install --no-cache-dir pymongo

EXPOSE 3000

CMD ["python", "main.py"]