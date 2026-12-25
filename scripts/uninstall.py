"""Restore the files owned by customize_herdr and the previous layout."""

if __package__:
    from .install import main
else:
    from install import main


if __name__ == "__main__":
    main(remove=True)
