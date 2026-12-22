FROM m.daocloud.io/docker.io/library/python:3.12-slim
RUN pip install --no-cache-dir openpyxl==3.1.5 Pillow==11.3.0 numpy==2.2.6 opencv-python-headless==4.12.0.88 rapidocr-onnxruntime==1.4.4
RUN pip uninstall -y opencv-python && pip install --no-cache-dir --force-reinstall --no-deps opencv-python-headless==4.12.0.88
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /service
ENTRYPOINT ["python","-u","server.py"]
