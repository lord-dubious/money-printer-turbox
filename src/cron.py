# RUN THIS N AMOUNT OF TIMES
import sys

from status import *
from cache import get_accounts
from config import get_verbose
from llm_provider import select_model
from post_bridge_integration import maybe_crosspost_youtube_short
from analytics import run_channel_analysis


def main():
    """Main function to post content to Twitter or upload videos to YouTube.

    This function determines its operation based on command-line arguments:
    - If the purpose is "twitter", it initializes a Twitter account and posts a message.
    - If the purpose is "youtube", it initializes a YouTube account, generates a video with TTS, and uploads it.

    Command-line arguments:
        sys.argv[1]: A string indicating the purpose, either "twitter" or "youtube".
        sys.argv[2]: A string representing the account UUID.

    The function also handles verbose output based on user settings and reports success or errors as appropriate.

    Args:
        None. The function uses command-line arguments accessed via sys.argv.

    Returns:
        None. The function performs operations based on the purpose and account UUID and does not return any value."""
    if len(sys.argv) < 2:
        error("Purpose is required.")
        sys.exit(1)

    purpose = str(sys.argv[1])
    if purpose in {"youtube-analysis", "youtube-operator"}:
        account_id = ""
        model = str(sys.argv[2]) if len(sys.argv) > 2 else None
    else:
        account_id = str(sys.argv[2]) if len(sys.argv) > 2 else ""
        model = str(sys.argv[3]) if len(sys.argv) > 3 else None

    if model:
        select_model(model)

    verbose = get_verbose()

    if purpose == "twitter":
        from classes.Twitter import Twitter

        accounts = get_accounts("twitter")

        if not account_id:
            error("Account UUID cannot be empty.")

        for acc in accounts:
            if acc["id"] == account_id:
                if verbose:
                    info("Initializing Twitter...")
                twitter = Twitter(
                    acc["id"], acc["nickname"], acc["firefox_profile"], acc["topic"]
                )
                twitter.post()
                if verbose:
                    success("Done posting.")
                break
    elif purpose == "youtube":
        from classes.Tts import TTS
        from classes.YouTube import YouTube
        from youtube_workflow import (
            finalize_upload,
            generate_planned_video,
            should_use_story_planning,
            sync_recent_analytics,
        )

        tts = TTS()

        accounts = get_accounts("youtube")

        if not account_id:
            error("Account UUID cannot be empty.")

        for acc in accounts:
            if acc["id"] == account_id:
                if verbose:
                    info("Initializing YouTube...")
                youtube = YouTube(
                    acc["id"],
                    acc["nickname"],
                    acc["firefox_profile"],
                    acc["niche"],
                    acc["language"],
                )
                if should_use_story_planning(acc["niche"]):
                    try:
                        sync_recent_analytics()
                    except Exception as exc:
                        warning(f"Analytics sync skipped: {exc}")

                    planned_run = generate_planned_video(youtube, tts)
                    upload_result = finalize_upload(youtube, planned_run)

                    if upload_result["upload_verified"]:
                        if verbose:
                            success("Uploaded Short.")
                        maybe_crosspost_youtube_short(
                            video_path=youtube.video_path,
                            title=youtube.metadata.get("title", ""),
                            interactive=False,
                        )
                    elif upload_result["upload_success"]:
                        warning(
                            "YouTube upload appears to have succeeded, but the public URL could not be verified. Skipping Post Bridge cross-post."
                        )
                    else:
                        warning(
                            "YouTube upload failed. Skipping Post Bridge cross-post."
                        )
                else:
                    youtube.generate_video(tts)
                    upload_success = youtube.upload_video()
                    if upload_success:
                        if verbose:
                            success("Uploaded Short.")
                        maybe_crosspost_youtube_short(
                            video_path=youtube.video_path,
                            title=youtube.metadata.get("title", ""),
                            interactive=False,
                        )
                    else:
                        warning(
                            "YouTube upload failed. Skipping Post Bridge cross-post."
                        )
                break
    elif purpose == "youtube-analysis":
        analysis_result = run_channel_analysis(lookback_days=120)
        if verbose:
            success("Generated channel analysis report.")
            info(f"JSON report: {analysis_result['json_path']}", False)
            info(f"Markdown report: {analysis_result['markdown_path']}", False)
    elif purpose == "youtube-operator":
        from youtube_operator import run_youtube_operator

        operator_result = run_youtube_operator(account_id=account_id)
        if verbose:
            success(
                f"YouTube operator finished with status: {operator_result['status']}"
            )
    else:
        error("Invalid Purpose, exiting...")
        sys.exit(1)


if __name__ == "__main__":
    main()
