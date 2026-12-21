FROM python:3.11-slim

WORKDIR /app

# Install Python scientific & 3D geometry stack (wheels include GEOS C++ inside shapely)
COPY bridge_strand_studio/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bridge_strand_studio/core ./core
COPY bridge_strand_studio/web ./web
COPY bridge_strand_studio/server.py .

# Universal cloud port (Hugging Face Spaces defaults to 7860; Render/Railway/Zeabur override via $PORT)
ENV HOST=0.0.0.0
ENV PORT=7860
EXPOSE 7860

CMD ["python", "server.py", "--no-browser"]
