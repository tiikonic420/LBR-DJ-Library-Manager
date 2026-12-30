"""P31 — différences entre deux résultats fonctionnels. Fonction pure."""


def differences(a, b, chemin="", limite=50):
    """Liste des chemins qui diffèrent entre deux résultats."""
    if type(a) is not type(b):
        return [chemin or "/"]
    trouve = []
    if isinstance(a, dict):
        for cle in sorted(set(a) | set(b), key=str):
            if cle not in a or cle not in b:
                trouve.append(f"{chemin}/{cle} (absent d'un côté)")
            else:
                trouve += differences(a[cle], b[cle], f"{chemin}/{cle}", limite)
            if len(trouve) >= limite:
                break
    elif isinstance(a, list):
        if len(a) != len(b):
            trouve.append(f"{chemin} (longueur {len(a)} / {len(b)})")
        for i, (x, y) in enumerate(zip(a, b)):
            trouve += differences(x, y, f"{chemin}[{i}]", limite)
            if len(trouve) >= limite:
                break
    elif a != b:
        trouve.append(chemin)
    return trouve[:limite]
