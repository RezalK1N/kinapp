# Essai de reconnaissance des visages (« Mes photos »), sur une VM à part. Voir docs/mes-photos.md
FROM python:3.13-slim
WORKDIR /app
ENV ORT_DISABLE_TELEMETRY=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
# Modèles téléchargés à la construction seulement, empreinte vérifiée. Ensuite, aucun accès
# à Internet n'est nécessaire.
ADD --checksum=sha256:8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4 https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx /modeles/
ADD --checksum=sha256:0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79 https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx /modeles/
ADD --checksum=sha256:a7933ea5330113b01c9b60351d8f4c33003f145d8470ac5f0e52ee2effe25c60 https://huggingface.co/fal/AuraFace-v1/resolve/main/glintr100.onnx /modeles/
COPY *.py ./
RUN useradd --uid 4677 kinapp && chmod -R a+rX /modeles && mkdir /donnees && chown kinapp /donnees
USER kinapp
ENTRYPOINT ["python", "essai.py"]
