import argparse
import sys

from .categories import CategoryError, load_categories
from .classifier import ClassifyError, classify_books, make_classifier
from .config import STATE_DIR, ConfigError, load_settings
from .contract import check_contract
from .grimmory import GrimmoryClient, GrimmoryError
from .plan import PlanError, count, load_plan, save_plan, tag_counts
from .review import Review
from .shelves import confirm, sync_shelves
from .tagging import apply_plan

PLAN_FILE = STATE_DIR / "plan.txt"

COMMANDS_HELP = """\
commands:
  plan     classify books without a category tag, then open the review (default)
  review   open the review on the last plan
  apply    add the tags from the last plan
  shelves  create a magic shelf per category, fix shelves with another rule
  check    check that the Grimmory API has everything this script uses"""


def parse_args(argv):
    parser = argparse.ArgumentParser(prog="grimmory-sync", epilog=COMMANDS_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     description="Sort Grimmory books into magic shelves with an LLM.")
    parser.add_argument("command", nargs="?", default="plan",
                        choices=["plan", "review", "apply", "shelves", "check"])
    parser.add_argument("--library", help="plan: only this library, by name or id")
    parser.add_argument("--limit", type=int, help="plan: only the first N books")
    parser.add_argument("--no-lookup", action="store_true", help="plan: never look books up online")
    parser.add_argument("--backend", choices=["claude-code", "claude", "ollama"],
                        help="claude-code uses the Claude subscription, claude uses API credits. Default: from the config")
    parser.add_argument("--yes", action="store_true", help="apply, shelves: do not ask")
    parser.add_argument("--skip-api-check", action="store_true", help="run without the API check")
    return parser.parse_args(argv)


def has_category_tag(book, categories):
    tags = set((book.get("metadata") or {}).get("tags") or [])
    return any(name in tags for name in categories.names)


def in_library(book, library):
    return (str(book.get("libraryId")) == library
            or (book.get("libraryName") or "").casefold() == library.casefold())


def run_plan(args, client, settings, categories):
    books = [b for b in client.all_books() if not has_category_tag(b, categories)]
    if args.library:
        books = [b for b in books if in_library(b, args.library)]
    books = books[:args.limit] if args.limit else books
    if not books:
        print("Nothing to do: every book has a category tag.")
        return
    new_classifier = lambda: make_classifier(args.backend or settings.backend, settings, categories)
    classifier = new_classifier()
    print(f"Classifying {count(len(books), 'book')} with {classifier.name}.")
    entries = classify_books(classifier, books, lookup=not args.no_lookup)
    save_plan(PLAN_FILE, entries, categories, classifier.name)
    Review(client, categories, entries, classifier.name, PLAN_FILE, new_classifier).run()


def run_review(args, client, settings, categories):
    entries, model_name = load_plan(PLAN_FILE, categories)
    new_classifier = lambda: make_classifier(args.backend or settings.backend, settings, categories)
    Review(client, categories, entries, model_name, PLAN_FILE, new_classifier).run()


def run_apply(args, client, settings, categories):
    entries, _ = load_plan(PLAN_FILE, categories)
    books, tags = tag_counts(entries)
    if confirm(f"Add {count(tags, 'tag')} to {count(books, 'book')}?", args.yes):
        apply_plan(client, entries, categories)
    else:
        print("Nothing was saved.")


def run_shelves(args, client, settings, categories):
    sync_shelves(client, categories, args.yes)


COMMANDS = {"plan": run_plan, "review": run_review, "apply": run_apply, "shelves": run_shelves}


def run_check(client):
    problems, note = check_contract(client, STATE_DIR)
    if note:
        print(note)
    if problems:
        print("The Grimmory API no longer matches this script. Nothing was changed.")
        print("\n".join(f"  {p}" for p in problems))
        print(f"The current spec is in {STATE_DIR / 'api-docs.json'}")
        return 2
    return 0


def main(argv=None):
    args = parse_args(argv)
    try:
        settings = load_settings()
        categories = load_categories()
        client = GrimmoryClient(settings)
        if args.command == "check":
            status = run_check(client)
            if status == 0:
                print("The Grimmory API has everything this script uses.")
            return status
        if not args.skip_api_check and run_check(client):
            return 2
        COMMANDS[args.command](args, client, settings, categories)
    except (ConfigError, CategoryError, GrimmoryError, ClassifyError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except PlanError as error:
        print("The plan file has problems:\n" + "\n".join(f"  {p}" for p in error.problems),
              file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0
