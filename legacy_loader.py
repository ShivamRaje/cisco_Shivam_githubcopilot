# refactor this function using the modern python best practices
# add type hints and improve readability
# for error handling for file operations

import json


def loadUsers(file: str) -> list[dict]:
    try:
        with open(file, "r") as f:
            data = f.read()
    except FileNotFoundError:
        print(f"File {file} not found.")
        return []
    except json.JSONDecodeError:
        print(f"Error decoding JSON from file {file}.")
        return []

    users = json.loads(data)

    result = []

    for u in users:
        if u["active"]==True:
            result.append(u)

    return result