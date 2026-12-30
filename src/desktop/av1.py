if __name__ == "__main__":
    from selkies import __version__
    from selkies.__main__ import main

    if __version__ == "2.1.0":
        from selkies.webrtc import pacer

        pacer.PACE_FACTOR = 5.0

    raise SystemExit(main())
