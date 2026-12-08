# backup-tool

Versioned folder backups with an automatic **restore test**, using only the Python standard library (3.8+). Works on Windows, macOS and Linux.

A backup you have never restored is only a hope. This tool proves each backup can be restored by extracting random files and checking them against a SHA-256 manifest.

## Commands
| Command | What it does |
|---|---|
| `backup` | Creates a dated ZIP of a folder with a SHA-256 manifest of every file. |
| `prune` | Keeps the last N daily backups plus the first backup of each of the last M months. |
| `verify` | Restore test: extracts random files from the latest backup to a temp folder and checks their hashes. Reports FAIL if the backup is damaged. |
| `restore` | Restores one file or the whole backup to a folder you choose. |

Every action is logged to `backup_log.csv` in the destination, so you can see when the last good backup and the last restore test happened.

## Usage
```bash
python backup_tool.py backup  --source "C:/Users/Ana/Documents" --dest "E:/Backups/Documents"
python backup_tool.py prune   --dest "E:/Backups/Documents" --keep-daily 14 --keep-monthly 6
python backup_tool.py verify  --dest "E:/Backups/Documents" --samples 5
python backup_tool.py restore --dest "E:/Backups/Documents" --to "C:/Restored" --file "Invoices/2026-11.pdf"
```

## Run it every day (Windows)
Task Scheduler > Create Basic Task > Daily > Start a program:
- Program: `python`
- Arguments: `"C:/tools/backup_tool.py" backup --source ... --dest ...`

## License
MIT
