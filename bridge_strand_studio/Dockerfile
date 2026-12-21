FROM python:3.11-slim

WORKDIR /app

# Install Python scientific & 3D geometry stack (wheels include GEOS C++ inside shapely)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY core ./core
COPY web ./web
COPY server.py .

# Hugging Face Spaces uses port 7860 by default; Render/Railway override via $PORT
ENV HOST=0.0.0.0
ENV PORT=7860
EXPOSE 7860

CMD ["python", "server.py", "--no-browser"]
