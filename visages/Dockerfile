# Essai de reconnaissance des visages (« Mes photos »), sur une VM à part. Voir docs/mes-photos.md

# 1. Conversion de MagFace (fichier des auteurs, github.com/IrvingMeng/MagFace). PyTorch ne va pas dans l'image finale.
FROM python:3.13-slim AS magface
RUN pip install --no-cache-dir torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir onnx==1.24.0
ADD --checksum=sha256:4e0611e0267a157bd9f6c4d034b424271515a8cac49e5f3cb98d3daf558403e7 https://drive.usercontent.google.com/download?id=1QPNOviu_A8YDk9Rxe8hgMIXvDKzh6JMG&export=download&confirm=t /magface.pth
COPY convertir.py /
RUN python /convertir.py /magface.pth /magface_iresnet50.onnx

# 2. L'outil
FROM python:3.13-slim
WORKDIR /app
ENV ORT_DISABLE_TELEMETRY=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Modèles téléchargés à la construction seulement, empreinte vérifiée. Ensuite, aucun accès
# à Internet n'est nécessaire.
ADD --checksum=sha256:8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx /modeles/
ADD --checksum=sha256:0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79 https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx /modeles/
COPY --from=magface /magface_iresnet50.onnx /modeles/
COPY *.py ./
RUN useradd --uid 4677 kinapp && chmod -R a+rX /modeles && mkdir /donnees && chown kinapp /donnees
USER kinapp
ENTRYPOINT ["python", "essai.py"]
