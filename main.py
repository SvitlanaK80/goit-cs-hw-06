"""
Запускаємо два процеси:
1) HTTP-сервер (порт 3000): віддає HTML/статичні файли, приймає форму з message.html.
2) Socket-сервер (порт 5000): приймає дані від HTTP-серверу та зберігає в MongoDB.

"""

from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from multiprocessing import Process
import mimetypes
import urllib.parse
import pathlib
import socket
import logging
import json

from pymongo.mongo_client import MongoClient
from pymongo.server_api import ServerApi

# MongoDB усередині docker-compose 
MONGO_URI = "mongodb://mongodb_service:27017"

HTTP_PORT = 3000 # Порт, на якому слухає HTTP-сервер

UDP_IP = "127.0.0.1" # IP і порт, на які HTTP надсилатиме дані форми
UDP_PORT = 5000 # Порт на якому Socket-сервер приймає данні

# Базова директорія (де лежать всі файли проекту
BASE_DIR = pathlib.Path(__file__).parent

def send_data_to_socket(data: dict) -> None:

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server = (UDP_IP, UDP_PORT)
    payload = json.dumps(data).encode()
    sock.sendto(payload, server)
    sock.close()

# HTTP-СЕРВЕР

class HttpGetHandler(BaseHTTPRequestHandler):

    def do_GET(self): # віддає html і статичні файли, або 404.

        parsed_url = urllib.parse.urlparse(self.path)
        route = parsed_url.path
        logging.info(f"HTTP GET {route}")

        if route in ("/", "/index.html"):
            self.send_html_file("index.html")
        elif route == "/message.html":
            self.send_html_file("message.html")
        elif route == "/style.css" or route == "/logo.png":
            # Віддаємо статичні файли (css / png)
            self.send_static(route.lstrip("/"))
        else:
            # Якщо маршруту немає — повертаємо 404 сторінку
            self.send_html_file("error.html", status_code=404)

    def do_POST(self): # приймає форму з /message (username, message) та відправляє цю інформацію через UDP на Socket-сервер.

        logging.info(f"HTTP POST {self.path}")

        if self.path == "/message":
            # Читаємо тіло запиту
            content_length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(content_length).decode()

            # Парсимо рядок форми в словник
            form = urllib.parse.parse_qs(body)

            # Дістаємо поля форми; якщо чогось немає — ставимо дефолт
            message = {
                "username": form.get("username", ["Anonymous"])[0],
                "message": form.get("message", [""])[0],
            }
            logging.info(f"Form data: {message}")

            # Відправляємо ці дані на Socket-сервер
            try:
                send_data_to_socket(message)
            except Exception as e:
                logging.exception(f"Помилка надсилання в Socket: {e}")

            # Відповідаємо користувачу: віддаємо index.html
            self.send_html_file("index.html")
        else:
            # Якщо POST не на /message — 404
            self.send_html_file("error.html", status_code=404)

    def send_html_file(self, filename: str, status_code: int = 200) -> None:

        file_path = BASE_DIR / filename
        try:
            with open(file_path, "rb") as f:
                self.send_response(status_code)
                self.send_header("Content-type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(f.read())
        except FileNotFoundError:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"<h1>404 Not Found</h1>")

    def send_static(self, filename: str) -> None: # Віддаємо статичні файли css / png

        file_path = BASE_DIR / filename
        mime_type, _ = mimetypes.guess_type(file_path)
        try:
            with open(file_path, "rb") as f:
                self.send_response(200)
                self.send_header("Content-type", mime_type or "application/octet-stream")
                self.end_headers()
                self.wfile.write(f.read())
        except FileNotFoundError:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"<h1>404 Not Found</h1>")


def run_http_server() -> None: # Запуск HTTP-сервер порту 3000

    server_address = ("0.0.0.0", HTTP_PORT)
    http = HTTPServer(server_address, HttpGetHandler)
    logging.info(f"HTTP server started at http://localhost:{HTTP_PORT}")
   
    http.serve_forever()

# Робота з MongoDB

def save_data(data: dict) -> None: # Зберігає отримані дані до MongoDB

    # Підключаємося до MongoDB
    client = MongoClient(MONGO_URI, server_api=ServerApi("1"))
    db = client["messages_db"]          # ім'я бази даних
    collection = db["messages"]         # ім'я колекції

    # Готуємо документ згідно вимог завдання
    document = {
        "date": str(datetime.now()),   # час отримання повідомлення
        "username": data.get("username", "Anonymous"),
        "message": data.get("message", ""),
    }

    # Запис у колекцію
    collection.insert_one(document)
    logging.info(f"Saved to MongoDB: {document}")

# Робота з Socket сервером 

def run_socket_server(ip: str, port: int) -> None:

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server = (ip, port)
    sock.bind(server)
    logging.info(f"Socket server started at {ip}:{port}")

    while True:
        try:
            data, addr = sock.recvfrom(4096)  # отримали байти та адресу відправника
            logging.info(f"UDP packet from {addr}: {data!r}")

            message = json.loads(data.decode()) # # Декодуємо JSON у словник

            save_data(message) # Зберігаємо в БД у потрібному форматі
        except json.JSONDecodeError:
            logging.exception("Отримано невалідний JSON")
        except Exception as e:
            logging.exception(f"Помилка в Socket-сервері: {e}")

# Виконання

if __name__ == "__main__":
    # Логування у консоль, рівень INFO
    logging.basicConfig(level=logging.INFO, format="%(processName)s %(message)s")

    # Створюємо окремі процеси для HTTP-серверу та Socket-серверу
    http_process = Process(target=run_http_server, name="HTTP-Process")
    socket_process = Process(target=run_socket_server, args=(UDP_IP, UDP_PORT), name="Socket-Process")

    http_process.start()
    socket_process.start()

    http_process.join()
    socket_process.join()