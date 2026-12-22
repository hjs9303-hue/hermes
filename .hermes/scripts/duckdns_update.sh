#!/bin/bash
source ~/.hermes/secrets/duckdns.env
curl -fsS -m 8 "https://www.duckdns.org/update?domains=musewave&token=$DuckDNS_Token&ip=" >/dev/null 2>&1
