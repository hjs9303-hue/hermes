# Systemd Service Templates — Hermes Dashboard Stack

Complete service files with memory limits for OOM protection.

## Dashboard Service (`hermes-dashboard.service`)
```ini
[Unit]
Description=Hermes Dashboard Web Server
Requires=hermes-dashboard.socket
After=hermes-dashboard.socket
BindsTo=hermes-dashboard.socket

[Service]
Type=simple
User=fred9303
WorkingDirectory=/home/fred9303
Environment=HERMES_HOME=/home/fred9303/.hermes
Environment=PYTHONPATH=/home/fred9303/.hermes:/home/fred9303/.hermes/libs
Environment=PATH=/home/fred9303/.hermes/hermes-agent/.venv/bin:/usr/bin:/bin
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/services/runtime/dashboard/server.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal
KillMode=mixed
TimeoutStopSec=10
TimeoutStartSec=30
MemoryMax=1G
MemoryHigh=800M
MemorySwapMax=512M

[Install]
WantedBy=multi-user.target
Also=hermes-dashboard.socket
```

## Dashboard Socket (`hermes-dashboard.socket`)
```ini
[Unit]
Description=Hermes Dashboard Web Server Socket
PartOf=hermes-dashboard.service

[Socket]
ListenStream=8082
ReusePort=yes
FreeBind=yes

[Install]
WantedBy=sockets.target
```

## YouTube Batch Pipeline (`hermes-youtube-batch.service`)
```ini
[Unit]
Description=Hermes YouTube Batch Pipeline
After=network.target

[Service]
Type=simple
User=fred9303
WorkingDirectory=/home/fred9303
Environment=HERMES_HOME=/home/fred9303/.hermes
Environment=PYTHONPATH=/home/fred9303/.hermes:/home/fred9303/.hermes/libs
Environment=PATH=/home/fred9303/.hermes/hermes-agent/.venv/bin:/usr/bin:/bin
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/knowledge_base/youtube_pipeline.py batch --limit 20
Restart=on-failure
RestartSec=30
StandardOutput=journal
StandardError=journal
MemoryMax=2G
MemoryHigh=1.5G
MemorySwapMax=1G

[Install]
WantedBy=multi-user.target
```

## YouTube Bridge Pipeline (`hermes-youtube-bridge.service`)
```ini
[Unit]
Description=Hermes YouTube Bridge Pipeline
After=network.target

[Service]
Type=simple
User=fred9303
WorkingDirectory=/home/fred9303
Environment=HERMES_HOME=/home/fred9303/.hermes
Environment=PYTHONPATH=/home/fred9303/.hermes:/home/fred9303/.hermes/libs
Environment=PATH=/home/fred9303/.hermes/hermes-agent/.venv/bin:/usr/bin:/bin
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/knowledge_base/youtube_pipeline.py bridge --limit 50
Restart=on-failure
RestartSec=30
StandardOutput=journal
StandardError=journal
MemoryMax=2G
MemoryHigh=1.5G
MemorySwapMax=1G

[Install]
WantedBy=multi-user.target
```

## Validation Loop Runner (`hermes-validation-runner.service`)
```ini
[Unit]
Description=Hermes Investment Validation Loop Runner
After=network.target postgresql.service
Wants=postgresql.service

[Service]
Type=simple
User=fred9303
WorkingDirectory=/home/fred9303
Environment=HERMES_HOME=/home/fred9303/.hermes
Environment=PYTHONPATH=/home/fred9303/.hermes:/home/fred9303/.hermes/libs
Environment=PATH=/home/fred9303/.hermes/hermes-agent/.venv/bin:/usr/bin:/bin
ExecStart=/home/fred9303/.hermes/hermes-agent/.venv/bin/python /home/fred9303/.hermes/scripts/investment/validation_loop_runner.py
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal
MemoryMax=1G
MemoryHigh=800M
MemorySwapMax=512M

[Install]
WantedBy=multi-user.target
```

## Deployment Commands
```bash
# Copy to systemd
sudo cp *.service /etc/systemd/system/
sudo cp *.socket /etc/systemd/system/
sudo systemctl daemon-reload

# Enable and start
sudo systemctl enable hermes-dashboard.socket hermes-dashboard.service
sudo systemctl enable hermes-youtube-batch.service
sudo systemctl enable hermes-youtube-bridge.service
sudo systemctl enable hermes-validation-runner.service

sudo systemctl start hermes-dashboard.socket
sudo systemctl start hermes-dashboard.service
sudo systemctl start hermes-youtube-batch.service
sudo systemctl start hermes-youtube-bridge.service
sudo systemctl start hermes-validation-runner.service

# Check status
sudo systemctl status hermes-dashboard.service hermes-youtube-batch.service hermes-youtube-bridge.service hermes-validation-runner.service
```

## Memory Limits Summary

| Service | MemoryMax | MemoryHigh | MemorySwapMax |
|---------|-----------|------------|---------------|
| hermes-dashboard | 1G | 800M | 512M |
| hermes-youtube-batch | 2G | 1.5G | 1G |
| hermes-youtube-bridge | 2G | 1.5G | 1G |
| hermes-validation-runner | 1G | 800M | 512M |

**Key principle**: Set `MemoryMax` on ALL long-running services to prevent OOM kills.