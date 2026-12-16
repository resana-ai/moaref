import uvicorn


def main() -> None:
    uvicorn.run(
        "moaref_share.main:create_app",
        factory=True,
        host="0.0.0.0",  # noqa: S104 — container port
        port=8080,
        proxy_headers=True,
        forwarded_allow_ips="*",
        log_config=None,
        access_log=False,
        timeout_graceful_shutdown=10,
    )


if __name__ == "__main__":
    main()
