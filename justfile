set positional-arguments

# List the recipes
default:
    @just --list

# Install the dependencies
sync:
    uv sync

# Split a song into its stems: just split "song.mp3" [--stems 4] [--split-guitars] [--out FOLDER]
[no-cd]
split *args:
    uv run --project "{{ justfile_directory() }}" demix "$@"

# Write a draft guitar tab: just tab "song-stems/guitar.wav" [--out FILE.gp5]
[no-cd]
tab *args:
    uv run --project "{{ justfile_directory() }}" demix-tab "$@"

# Open the browser page
[no-cd]
ui *args:
    uv run --project "{{ justfile_directory() }}" demix-ui "$@"

# Run the tests
test *args:
    uv run pytest "$@"

# Lint and check the formatting
lint:
    uv run ruff check
    uv run ruff format --check

# Fix lint problems and format
fmt:
    uv run ruff check --fix
    uv run ruff format

# Lint and test
check: lint test

# Install demix, demix-tab and demix-ui as commands everywhere
install:
    uv tool install --editable .
