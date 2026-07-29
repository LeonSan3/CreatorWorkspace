from creator_workspace.app import create_application


def main() -> int:
    application, window = create_application()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())

