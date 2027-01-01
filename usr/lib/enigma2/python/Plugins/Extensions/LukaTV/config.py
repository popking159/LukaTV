import json
import os

# Save outside the plugin folder so accounts aren't lost during plugin updates
CONFIG_FILE = "/etc/enigma2/lukatv_accounts.json"


def load_config():
    """
    Loads accounts from the JSON file.
    If the file does not exist, it creates it with example credentials.
    """
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                data = json.load(f)

                # Ensure the basic structure always exists
                if "xtream" not in data:
                    data["xtream"] = []
                if "stalker" not in data:
                    data["stalker"] = []

                return data
        except json.JSONDecodeError as e:
            print(f"[Luka TV Config] Error parsing config file: {e}")
        except Exception as e:
            print(f"[Luka TV Config] Unknown error reading config: {e}")

    # Default structure with EXAMPLES if the file doesn't exist
    default_data = {
        "xtream": [
            {
                "name": "Example Xtream (Edit Me)",
                "host": "http://your-xtream-host.com:8080",
                "username": "your_username",
                "password": "your_password"
            }
        ],
        "stalker": [
            {
                "name": "Example Stalker (Edit Me)",
                "url": "http://your-stalker-portal.com:8080/c/",
                "mac": "00:1A:79:11:22:33"
            }
        ]
    }

    # Create the file with the example data
    save_config(default_data)
    return default_data


def save_config(data):
    """
    Saves the account dictionary back to the JSON file.
    """
    try:
        with open(CONFIG_FILE, "w") as f:
            # indent=4 makes the JSON file nicely formatted and easy to read via FTP
            json.dump(data, f, indent=4)
    except Exception as e:
        print(f"[Luka TV Config] Error saving config file: {e}")


def add_xtream_account(name, host, username, password):
    """Utility to quickly add an Xtream account programmatically."""
    data = load_config()
    data["xtream"].append({
        "name": name,
        "host": host,
        "username": username,
        "password": password
    })
    save_config(data)


def add_stalker_account(name, portal_url, mac_address):
    """Utility to quickly add a Stalker account programmatically."""
    data = load_config()
    data["stalker"].append({
        "name": name,
        "url": portal_url,
        "mac": mac_address
    })
    save_config(data)
