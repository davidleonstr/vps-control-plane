# Socket.IO keeps per-connection state in memory, so exactly one worker is required.
workers = 1
worker_class = "geventwebsocket.gunicorn.workers.GeventWebSocketWorker"
bind = "127.0.0.1:8000"
timeout = 60
accesslog = "-"
errorlog = "-"
control_socket_disable = True  # the service account has no writable home directory
