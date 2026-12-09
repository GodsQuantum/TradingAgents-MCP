#!/bin/sh
set -eu
TRADINGAGENTS_TEST_SERVER=/app/server.py python -B /contract/test_settlement_contract.py
python /app/server.py --host 127.0.0.1 --port 18770 --path /mcp >/tmp/server.log 2>&1 &
pid=$!
ok=no
for i in $(seq 1 45); do
 if python -c 'import socket;s=socket.create_connection(("127.0.0.1",18770),timeout=2);s.close()' 2>/dev/null;then
  ok=yes;break
 fi
 sleep 2
done
if [ "$ok" != yes ];then tail -90 /tmp/server.log;exit 1;fi
python /contract/verify_tools.py || { tail -100 /tmp/server.log;exit 1; }
kill "$pid" 2>/dev/null || true
echo TRADINGAGENTS_REAL_MCP_PARITY_NO_LLM_JOBS_STARTED
