// Load the official API only after someone chooses to play a YouTube entry.
let loading;
function loadAPI() {
  if (window.YT?.Player) return Promise.resolve(window.YT);
  if (loading) return loading;

  loading = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    const timer = setTimeout(fail, 15000);
    function fail() {
      clearTimeout(timer);
      script.onerror = null;
      script.remove();
      delete window.onYouTubeIframeAPIReady;
      loading = undefined;
      reject(
        new Error(
          "Could not load YouTube. Check your connection and try again.",
        ),
      );
    }
    window.onYouTubeIframeAPIReady = () => {
      clearTimeout(timer);
      delete window.onYouTubeIframeAPIReady;
      script.onerror = null;
      resolve(window.YT);
    };
    script.onerror = fail;
    script.src = "https://www.youtube.com/iframe_api";
    document.head.append(script);
  });
  return loading;
}

export function createPlayer(
  container,
  { videoId, playlistId },
  { onState, onEnd, onError, onPlaylist },
) {
  const mount = document.createElement("div");
  container.replaceChildren(mount);
  let player, timer, level;
  let muted = false,
    ready = false,
    closed = false,
    reported = false;

  function destroy() {
    if (closed) return;
    closed = true;
    ready = false;
    clearTimeout(timer);
    player?.destroy();
    container.replaceChildren();
  }
  function fail(message, skippable = false) {
    if (closed) return;
    destroy();
    onError(message, skippable);
  }
  function sync({ data } = {}) {
    if (!ready) return;
    const ids = playlistId ? player.getPlaylist() : null;
    if (ids?.length && !reported) {
      reported = true;
      onPlaylist([...ids]);
    }
    if (closed) return;
    onState();
    if (
      !closed &&
      data === window.YT.PlayerState.ENDED &&
      (!playlistId ||
        (ids?.length && player.getPlaylistIndex() === ids.length - 1))
    ) {
      onEnd();
    }
  }
  function volume(fraction, mute) {
    level = fraction;
    muted = mute;
    if (!ready) return;
    player.setVolume(Math.round(100 * level));
    if (muted) player.mute();
    else player.unMute();
  }
  function move(delta) {
    if (!ready || !playlistId) return false;
    const target = player.getPlaylistIndex() + delta;
    if (!player.getPlaylist()?.[target]) return false;
    player.playVideoAt(target);
    return true;
  }

  loadAPI()
    .then((YT) => {
      if (closed) return;
      timer = setTimeout(
        () => fail("The YouTube player timed out. Try again."),
        15000,
      );
      player = new YT.Player(mount, {
        width: "100%",
        height: "100%",
        videoId: playlistId ? undefined : videoId,
        playerVars: {
          origin: location.origin,
          autoplay: 1,
          playsinline: 1,
          ...(playlistId && { listType: "playlist", list: playlistId }),
        },
        events: {
          onReady(event) {
            if (closed) return;
            clearTimeout(timer);
            player = event.target;
            ready = true;
            if (level !== undefined) volume(level, muted);
            sync();
          },
          onStateChange: sync,
          onAutoplayBlocked: () => sync(),
          onError({ data }) {
            if (data === 101 || data === 150)
              fail(
                "The owner disabled embedded playback. Open the link on YouTube.",
                true,
              );
            else if (data === 153)
              fail(
                "YouTube could not verify this site. Check the browser’s referrer settings.",
              );
            else
              fail(
                "YouTube could not play this link. It may be private or unavailable.",
                true,
              );
          },
        },
      });
    })
    .catch((error) => fail(error.message));

  return {
    destroy,
    volume,
    next: () => move(1),
    previous: () => move(-1),
    toggle() {
      if (!ready) return;
      if (this.paused) player.playVideo();
      else player.pauseVideo();
    },
    seek(seconds) {
      if (ready) player.seekTo(seconds, true);
    },
    get info() {
      if (!ready) return {};
      const { video_id, title, author } = player.getVideoData?.() || {};
      return video_id ? { video_id, title, author } : {};
    },
    get duration() {
      return ready ? player.getDuration() || 0 : 0;
    },
    get time() {
      return ready ? player.getCurrentTime() || 0 : 0;
    },
    get paused() {
      if (!ready) return true;
      const state = player.getPlayerState();
      const { PLAYING, BUFFERING } = window.YT.PlayerState;
      return state !== PLAYING && state !== BUFFERING;
    },
  };
}
