import json

SHELF_FIELDS = ("id", "name", "icon", "iconType", "isPublic")


def shelf_rule(name):
    # includes_any matches one tag exactly. equals on the tags field may compare the whole list.
    return {"type": "group", "join": "and", "rules": [
        {"field": "tags", "operator": "includes_any", "value": [name],
         "valueStart": None, "valueEnd": None}]}


def has_exact_rule(shelf, name):
    try:
        rules = json.loads(shelf.get("filterJson") or "{}").get("rules") or []
    except ValueError:
        return False
    return (len(rules) == 1 and rules[0].get("field") == "tags"
            and rules[0].get("operator") == "includes_any" and rules[0].get("value") == [name])


def confirm(question, assume_yes):
    return assume_yes or input(f"{question} [y/N] ").strip().lower() == "y"


def sync_shelves(client, categories, assume_yes=False):
    shelves = {s["name"].casefold(): s for s in client.magic_shelves()}
    missing, different = [], []
    for category in categories:
        shelf = shelves.get(category.name.casefold())
        if shelf is None:
            missing.append(category)
            status = "missing"
        elif has_exact_rule(shelf, category.name):
            status = "ok"
        else:
            different.append((category, shelf))
            status = "different rule"
        print(f"  {status:<15} {category.name}")

    names = {n.casefold() for n in categories.names}
    others = sorted(s["name"] for key, s in shelves.items() if key not in names)
    if others:
        print(f"Other magic shelves, left alone: {', '.join(others)}")
    if not missing and not different:
        print("Every category has a shelf with the exact tag rule.")
        return

    if missing and confirm(f"\nCreate {len(missing)} missing shelves?", assume_yes):
        for category in missing:
            client.save_magic_shelf({"name": category.name, "icon": category.icon, "iconType": "LUCIDE",
                                     "isPublic": False, "filterJson": json.dumps(shelf_rule(category.name))})
            print(f"  created  {category.name}")

    if different:
        print("\nThese shelves have another rule:")
        for category, shelf in different:
            print(f"  {category.name}: {shelf.get('filterJson')}")
        if confirm("Replace their rule with the exact tag rule?", assume_yes):
            for category, shelf in different:
                kept = {k: shelf[k] for k in SHELF_FIELDS if k in shelf}
                client.save_magic_shelf({**kept, "filterJson": json.dumps(shelf_rule(category.name))})
                print(f"  updated  {category.name}")
