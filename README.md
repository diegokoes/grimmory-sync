# grimmory-sync

My script to sort the books in my Grimmory library into magic shelves. Claude reads each book's metadata and picks up to three categories. I review the result in the terminal, and the script then adds the categories as tags through the Grimmory API. Each category has a magic shelf that matches its tag. The shelves sync to my Kobo.

## Setup

    python -m venv .venv
    .venv/bin/pip install -e .
    mkdir -p ~/.config/grimmory-sync
    cp config.example.toml ~/.config/grimmory-sync/config.toml
    chmod 600 ~/.config/grimmory-sync/config.toml

Fill in the Grimmory URL, user and password in the config file. The Grimmory user needs access to every library and permission to edit metadata.

The script runs Claude Code with `claude -p`, so the requests count against my Claude subscription. `--backend claude` calls the API instead and needs an `ANTHROPIC_API_KEY`.

## Commands

    books              classify books without a category tag and open the review
    books review       open the last plan again
    books apply        add the tags from the last plan
    books shelves      create a magic shelf for each category
    books check        check that the Grimmory API still has what the script uses

`books --limit 10` runs on 10 books. `books --backend ollama` uses a local model through Ollama.

The categories are in `grimmory_sync/categories.toml`.
