from .plan import count


def apply_plan(client, entries, categories):
    book_ids_by_tag = {}
    for entry in entries:
        for tag in entry.tags:
            book_ids_by_tag.setdefault(tag, []).append(entry.book_id)
    if not book_ids_by_tag:
        print("Nothing to tag.")
        return
    print()
    for tag in [n for n in categories.names if n in book_ids_by_tag]:
        book_ids = book_ids_by_tag[tag]
        try:
            client.add_tag(book_ids, tag)
            print(f"  {len(book_ids):>4}  {tag}")
        except Exception as error:
            print(f"  failed on {tag}: {error}")
    report_missing_tags(client, entries)


def report_missing_tags(client, entries):
    # Grimmory can return 204 and still skip a book, e.g. when its tags are locked.
    wanted = {e.book_id: e for e in entries if e.tags}
    missing = []
    for book in client.books_by_ids(wanted):
        metadata = book.get("metadata") or {}
        entry = wanted[int(book["id"])]
        absent = [t for t in entry.tags if t not in (metadata.get("tags") or [])]
        if absent:
            locked = metadata.get("tagsLocked") or metadata.get("allMetadataLocked")
            missing.append(f"  {entry.book_id:>6}  {entry.label}: {', '.join(absent)} not added"
                           + (", its tags are locked" if locked else ""))
    if missing:
        print(f"\n{count(len(missing), 'book')} did not get every tag:")
        print("\n".join(missing))
    else:
        print(f"\nRead back {count(len(wanted), 'book')}. Every tag is there.")
    print("Sync the Kobo to see the shelves.")
