import os
import shlex
import subprocess

from .categories import is_unsorted
from .classifier import ClassifyError, classify_books
from .plan import PlanError, count, load_plan, parse_tags, render_plan, save_plan, tag_counts
from .tagging import apply_plan

HELP = """\
  Enter                  add the tags to Grimmory
  m <ids> <tags>         set the tags, e.g.  m 812 940 novel, dys
  a <ids> <tag>          add a tag, e.g.  a 812 post
  d <ids> <tag>          remove a tag
  r <ids>: <note>        ask the model again with a note, e.g.  r 812: it is an essay
  r <category>: <note>   ask again for every book in a category, or in unsorted
  e                      edit the plan file in your editor
  s                      show the plan again
  q                      quit, keep the plan file, save nothing"""
CONFIRM_REASK_ABOVE = 20


def split_ids(text):
    """'812 940 novel, dys' becomes ({812, 940}, 'novel, dys')."""
    ids, rest = set(), []
    for token in text.split():
        if token.strip(",").isdigit() and not rest:
            ids.add(int(token.strip(",")))
        else:
            rest.append(token)
    return ids, " ".join(rest)


class Review:
    def __init__(self, client, categories, entries, model_name, plan_path, new_classifier):
        self.client = client
        self.categories = categories
        self.entries = entries
        self.model_name = model_name
        self.plan_path = plan_path
        self.new_classifier = new_classifier
        self.classifier = None
        self.plan_file_broken = False

    def save(self):
        save_plan(self.plan_path, self.entries, self.categories, self.model_name)

    def show(self, _args=""):
        print()
        print(render_plan(self.entries, self.categories))
        print(f"Plan file: {self.plan_path}")
        print(HELP)

    def run(self):
        self.save()
        self.show()
        commands = {"m": self.set_tags, "a": self.add_tag, "d": self.remove_tag,
                    "r": self.ask_again, "e": self.edit, "s": self.show,
                    "?": lambda _args: print(HELP), "h": lambda _args: print(HELP)}
        while True:
            books, tags = tag_counts(self.entries)
            try:
                command = input(f"\nEnter adds {count(tags, 'tag')} to {count(books, 'book')}. ? for help > ").strip()
            except (EOFError, KeyboardInterrupt):
                command = "q"
                print()
            action, _, args = command.partition(" ")
            action = action.lower()
            if action in ("q", "quit"):
                print(f"Quit. The plan is in {self.plan_path}. Nothing was saved to Grimmory.")
                return
            if self.plan_file_broken and action != "e":
                print("Fix the plan file first: e opens it.")
                continue
            if not command:
                if books:
                    apply_plan(self.client, self.entries, self.categories)
                    return
                print("Nothing to tag.")
            elif action in commands:
                commands[action](args.strip())
            else:
                print("Unknown command. ? shows the commands.")

    def change(self, ids, update, done):
        changed = [e for e in self.entries if e.book_id in ids]
        for entry in changed:
            update(entry)
            entry.confidence, entry.reason = "you", "changed by you"
        unknown = len(ids) - len(changed)
        print(f"{done}: {count(len(changed), 'book')}."
              + (f" Not in the plan: {count(unknown, 'id')}." if unknown else ""))
        self.save()

    def read_ids_and_tags(self, args, usage):
        ids, text = split_ids(args)
        tags, problem = parse_tags(text, self.categories)
        if not ids or not text:
            print(f"Usage: {usage}")
        elif problem:
            print(f"{problem}. Categories: {', '.join(self.categories.names)}")
        else:
            return ids, tags
        return None, None

    def set_tags(self, args):
        ids, tags = self.read_ids_and_tags(args, "m <ids> <tags>, e.g. m 812 novel, dys")
        if ids:
            self.change(ids, lambda e: setattr(e, "tags", list(tags)),
                        f"Set {', '.join(tags) or 'no tags'}")

    def add_tag(self, args):
        ids, tags = self.read_ids_and_tags(args, "a <ids> <tag>, e.g. a 812 dys")
        if ids and tags:
            self.change(ids, lambda e: e.tags.extend(t for t in tags if t not in e.tags),
                        f"Added {', '.join(tags)}")

    def remove_tag(self, args):
        ids, tags = self.read_ids_and_tags(args, "d <ids> <tag>, e.g. d 812 novel")
        if ids and tags:
            self.change(ids, lambda e: setattr(e, "tags", [t for t in e.tags if t not in tags]),
                        f"Removed {', '.join(tags)}")

    def ask_again(self, args):
        target, _, note = args.partition(":")
        ids, name = split_ids(target)
        if name and is_unsorted(name):
            ids = {e.book_id for e in self.entries if not e.tags}
        elif name:
            found = self.categories.matches(name)
            if len(found) != 1:
                print(f"'{name}' matches {' and '.join(found)}." if found else f"No category matches '{name}'.")
                return
            category = found[0]
            ids = {e.book_id for e in self.entries if category in e.tags}
        if not ids:
            print("Usage: r <ids>: <note>  or  r <category>: <note>")
            return
        if len(ids) > CONFIRM_REASK_ABOVE and input(f"Ask again for {count(len(ids), 'book')}? [y/N] ").lower() != "y":
            return
        self.classifier = self.classifier or self.new_classifier()
        print(f"Asking {self.classifier.name} again about {count(len(ids), 'book')}.")
        try:
            fresh = classify_books(self.classifier, self.client.books_by_ids(ids), note=note.strip() or None)
        except ClassifyError as error:
            print(f"Failed: {error}")
            return
        by_id = {e.book_id: e for e in fresh}
        for entry in self.entries:
            if entry.book_id in by_id:
                before = ", ".join(entry.tags) or "no tags"
                entry.__dict__.update(by_id[entry.book_id].__dict__)
                print(f"  {entry.book_id:>6}  {entry.label[:50]}: {before} to "
                      f"{', '.join(entry.tags) or 'no tags'}. {entry.reason}")
        self.save()

    def edit(self, _args=""):
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or "nano"
        subprocess.call(shlex.split(editor) + [str(self.plan_path)])
        try:
            self.entries, _ = load_plan(self.plan_path, self.categories)
        except PlanError as error:
            self.plan_file_broken = True
            print("The plan file has problems:")
            print("\n".join(f"  {p}" for p in error.problems))
            return
        self.plan_file_broken = False
        self.show()
