"""Entry point: avvia l'overlay con sottotitoli live + traduzione + sync OneNote."""
from app import build_app


def main() -> None:
    overlay = build_app()
    overlay.run()


if __name__ == "__main__":
    main()
