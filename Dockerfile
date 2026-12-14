FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CREATORVAULT_DATA=/data
WORKDIR /app
COPY requirements.txt requirements-sheets.txt ./
RUN pip install --no-cache-dir -r requirements-sheets.txt && useradd -u 10001 -m cv && mkdir /data && chown cv:cv /data
COPY *.py ./
COPY static ./static
USER cv
EXPOSE 8000
VOLUME ["/data"]
CMD ["python","-m","uvicorn","main:app","--host","0.0.0.0","--port","8000","--workers","1"]
