# Disaster recovery runbook

A backup you've never restored is a hope, not a backup. This is the
whole procedure - see `docs/deployment.md` for the reasoning behind it.

```
1. Terminal where docker-compose.prod.yml lives (VPS via ssh, or here for a drill).
2. Find latest dump: ls -t backups/*.dump | head -1
3. Restore: ./backend/scripts/restore.sh backups/<that-file>.dump
4. Reconnect cleanly: docker compose -f docker-compose.prod.yml restart backend
5. Verify: log in and confirm your latest run/data is visible.
```

That's it. `restore.sh` handles clearing out the target database before
loading the dump back in, so there's no separate "wipe first" step.
