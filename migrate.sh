#!/usr/bin/env bash
# Damn Antigravity IDE Migrator Launcher for macOS / Linux

set -euo pipefail

# Text colors
RED='\033[0;31m'
GREEN='\033[0;32m'
BLUE='\033[0;34m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${BLUE}==============================================${NC}"
echo -e "${BLUE}===    Damn Antigravity IDE Migrator       ===${NC}"
echo -e "${BLUE}==============================================${NC}"
echo ""

show_menu() {
    echo -e "Please select an option:"
    echo -e "  ${GREEN}1)${NC} Run Dry-Run Simulation (Safe Preview)"
    echo -e "  ${GREEN}2)${NC} Run Standard Migration (Full Live Merge)"
    echo -e "  ${GREEN}3)${NC} Restore Config from a Backup"
    echo -e "  ${GREEN}4)${NC} Cleanup All Migration Backups"
    echo -e "  ${RED}5)${NC} Exit"
    echo ""
}

run_dry_run() {
    echo -e "${YELLOW}Starting Dry-Run Simulation...${NC}"
    PYTHONPATH=. python3 -m src.main --dry-run --verbose
}

run_migration() {
    echo -e "${YELLOW}Starting Standard Migration...${NC}"
    PYTHONPATH=. python3 -m src.main
}

run_restore() {
    echo -n "Enter the absolute path of the backup directory: "
    read -r backup_path
    if [ -z "$backup_path" ]; then
        echo -e "${RED}[Error] Backup directory path cannot be empty.${NC}"
        return
    fi
    echo -e "${YELLOW}Restoring from backup: $backup_path...${NC}"
    PYTHONPATH=. python3 -m src.main --restore "$backup_path"
}

run_cleanup() {
    echo -e "${RED}WARNING: This will permanently delete all migration backups.${NC}"
    echo -n "Are you sure? (y/N): "
    read -r confirm
    if [[ "$confirm" =~ ^[Yy]$ ]]; then
        echo -e "${YELLOW}Cleaning up backups...${NC}"
        PYTHONPATH=. python3 -m src.main --cleanup
    else
        echo "Cleanup cancelled."
    fi
}

if [ $# -gt 0 ]; then
    # Forward arguments directly if passed via CLI
    PYTHONPATH=. python3 -m src.main "$@"
    exit 0
fi

while true; do
    show_menu
    echo -n "Enter selection [1-5]: "
    read -r opt
    case $opt in
        1)
            run_dry_run
            echo ""
            ;;
        2)
            run_migration
            echo ""
            ;;
        3)
            run_restore
            echo ""
            ;;
        4)
            run_cleanup
            echo ""
            ;;
        5)
            echo "Exiting."
            exit 0
            ;;
        *)
            echo -e "${RED}Invalid selection. Please choose 1-5.${NC}"
            echo ""
            ;;
    esac
done
