"""Réglages gunicorn de l'image (surcharges par variables d'environnement)."""
import os

bind = os.environ.get("GUNICORN_BIND", "0.0.0.0:7746")
workers = int(os.environ.get("GUNICORN_WORKERS", "3"))
threads = int(os.environ.get("GUNICORN_THREADS", "4"))
# Les lectures niki / Kfet / machines ont leurs propres délais courts ; 30 s = filet. Avec des
# threads, il surveille le processus et ne coupe pas une requête longue (Lise : jusqu'à 45 s).
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "30"))
graceful_timeout = 20
keepalive = 5
worker_tmp_dir = "/dev/shm"
# Pas de socket de pilotage (inutile ici, et l'utilisateur de l'image n'a pas de HOME).
control_socket_disable = True
# Seul le conteneur web (Caddy) joint l'API, sur le réseau interne du compose.
forwarded_allow_ips = "*"
accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("GUNICORN_LOG_LEVEL", "info")
access_log_format = '%({x-forwarded-for}i)s "%(r)s" %(s)s %(b)s %(M)sms'
