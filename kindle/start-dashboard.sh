#!/bin/sh
# Name: AI Dashboard
# Author: Local Codex and ZCode display
STATE=/mnt/us/ai-dashboard
APP=com.local.aistatus
TARGET=/var/local/mesquite/$APP
mkdir -p "$STATE"
exec >> "$STATE/start.log" 2>&1
date
[ "$(id -u)" = 0 ] || { echo 'Root Scriptlet required'; exit 1; }
for cmd in sqlite3 lipc-get-prop lipc-set-prop mesquite; do
    command -v "$cmd" >/dev/null 2>&1 || { echo "Missing $cmd"; exit 1; }
done
[ -f "$STATE/native-dashboard" ] && [ -f "$STATE/pairing.json" ] || { echo 'USB payload incomplete'; exit 1; }
if [ -f "$STATE/previous-screensaver" ]; then
    saved=$(cat "$STATE/previous-screensaver")
    case "$saved" in 0|1) lipc-set-prop com.lab126.powerd preventScreenSaver "$saved" && rm -f "$STATE/previous-screensaver" ;; esac
fi
chmod 700 "$STATE/native-dashboard"
"$STATE/native-dashboard" stop
sleep 1
mkdir -p "$TARGET" || exit 1
chmod 755 "$TARGET"
native_uid=$(id -u framework) && native_gid=$(id -g framework) || exit 1
chown "$native_uid:$native_gid" "$TARGET" || exit 1
{
    echo 'Native launch environment'; uname -r; id; umask
    ls -ld "$TARGET" "$TARGET/config.xml" "$TARGET/index.html" 2>/dev/null
} >> "$STATE/diagnostics.txt"
sqlite3 /var/local/appreg.db <<'SQL'
.timeout 3000
BEGIN IMMEDIATE;
INSERT OR IGNORE INTO interfaces(interface) VALUES('application');
INSERT OR IGNORE INTO handlerIds(handlerId) VALUES('com.local.aistatus');
INSERT OR REPLACE INTO properties(handlerId,name,value) VALUES('com.local.aistatus','lipcId','com.local.aistatus');
INSERT OR REPLACE INTO properties(handlerId,name,value) VALUES('com.local.aistatus','command','/usr/bin/mesquite -l com.local.aistatus -c file:///var/local/mesquite/com.local.aistatus/');
INSERT OR REPLACE INTO properties(handlerId,name,value) VALUES('com.local.aistatus','supportedOrientation','ULR');
INSERT OR REPLACE INTO properties(handlerId,name,value) VALUES('com.local.aistatus','default-chrome-style','NH');
COMMIT;
SQL
[ "$?" = 0 ] || { echo 'App registration failed'; exit 1; }
nohup "$STATE/native-dashboard" >> "$STATE/native.log" 2>&1 < /dev/null &
# Keep only application-related system errors, never dump general account logs.
nohup /bin/sh -c 'sleep 12; tail -n 300 /var/log/messages 2>/dev/null | grep -E "com[.]local[.]aistatus|mesquite.*(error|Error|fail|Fail|denied)" | tail -n 35 >> /mnt/us/ai-dashboard/diagnostics.txt' > /dev/null 2>&1 < /dev/null &
echo 'Native application scheduled'
