import os
import sys
from dataclasses import dataclass

@dataclass
class AppPaths:
    # Roaming AppData folders (contains settings.json and state.vscdb)
    old_roaming: str
    new_roaming: str
    
    # User Profile dot-folders (contains extensions and argv.json)
    old_dot: str
    new_dot: str
    
    # Gemini folders (contains conversations and brain states)
    old_gemini: str
    new_gemini: str

def resolve_paths() -> AppPaths:
    """Dynamically resolves migration paths on the user's system supporting Windows and macOS."""
    user_home = os.path.expanduser("~")
    
    if sys.platform == "darwin":  # macOS
        old_roaming = os.path.join(user_home, "Library", "Application Support", "Antigravity")
        new_roaming = os.path.join(user_home, "Library", "Application Support", "Antigravity IDE")
    elif sys.platform == "win32":  # Windows
        app_data = os.environ.get("APPDATA")
        if not app_data:
            raise EnvironmentError("APPDATA environment variable is not defined.")
        old_roaming = os.path.join(app_data, "Antigravity")
        new_roaming = os.path.join(app_data, "Antigravity IDE")
    else:  # Fallback for Linux or others
        old_roaming = os.path.join(user_home, ".config", "antigravity")
        new_roaming = os.path.join(user_home, ".config", "antigravity-ide")
        
    return AppPaths(
        old_roaming=old_roaming,
        new_roaming=new_roaming,
        old_dot=os.path.join(user_home, ".antigravity"),
        new_dot=os.path.join(user_home, ".antigravity-ide"),
        old_gemini=os.path.join(user_home, ".gemini", "antigravity"),
        new_gemini=os.path.join(user_home, ".gemini", "antigravity-ide")
    )
