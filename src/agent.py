# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp==1.26.0", "websockets==15.0.1"]
# ///

import sys

if __name__ == "__main__":
    if sys.argv[1:2] == ["--asr"] and sys.argv[3:4] == ["--remote-cli"]:
        from apps.mcp.remote_cli import main
        sys.exit(main(sys.argv[4:]))
    if sys.argv[1:2] == ["--asr"] and sys.argv[3:4] in (["install"], ["status"], ["remove"]):
        from apps.mcp.registration import main
        sys.exit(main(sys.argv[2], sys.argv[3:]))
    from apps.mcp.server import main
    main()
