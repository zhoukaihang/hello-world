// Spotify's official embed. Loaded only after someone plays a Spotify entry.
let loading;
function loadAPI() {
  if (loading) return loading;
  loading = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    const timer = setTimeout(fail, 15000);
    function fail() {
      clearTimeout(timer);
      script.remove();
      delete window.onSpotifyIframeApiReady;
      loading = undefined;
      reject(
        new Error(
          "Could not load Spotify. Check your connection and try again.",
        ),
      );
    }
    window.onSpotifyIframeApiReady = (api) => {
      clearTimeout(timer);
      script.onerror = null;
      resolve(api);
    };
    script.onerror = fail;
    script.src = "https://open.spotify.com/embed/iframe-api/v1";
    document.head.append(script);
  });
  return loading;
}

export function createPlayer(
  container,
  { spotifyUri },
  { onState, onEnd, onError },
) {
  const mount = document.createElement("div");
  container.replaceChildren(mount);
  // The embed does not report the end of a playlist or album, so only single
  // songs and episodes advance the Cadence queue.
  const single = /^spotify:(track|episode):/.test(spotifyUri);
  let controller, timer;
  let state = { isPaused: true, position: 0, duration: 0 };
  let ready = false,
    closed = false,
    ending = false;

  function destroy() {
    if (closed) return;
    closed = true;
    ready = false;
    clearTimeout(timer);
    controller?.destroy();
    container.replaceChildren();
  }
  function fail(message) {
    if (closed) return;
    destroy();
    onError(message);
  }
  function update({ data }) {
    if (closed) return;
    state = data;
    const { isPaused, position, duration } = data;
    const near = duration > 0 && position >= duration - 1500;
    // At the end the embed pauses, either at the end or rewound to zero.
    if (single && ending && isPaused && (near || position === 0)) {
      ending = false;
      onState();
      if (!closed) onEnd();
      return;
    }
    ending = near || (ending && isPaused);
    onState();
  }

  loadAPI()
    .then((api) => {
      if (closed) return;
      timer = setTimeout(
        () => fail("The Spotify player timed out. Try again."),
        15000,
      );
      api.createController(
        mount,
        { uri: spotifyUri, width: "100%", height: 352 },
        (created) => {
          if (closed) return created.destroy();
          controller = created;
          controller.addListener("ready", () => {
            if (closed || ready) return;
            clearTimeout(timer);
            ready = true;
            controller.play();
            onState();
          });
          controller.addListener("playback_update", update);
        },
      );
    })
    .catch((error) => fail(error.message));

  return {
    destroy,
    // Spotify's embed has no volume, next or previous controls.
    volume() {},
    next: () => false,
    previous: () => false,
    toggle() {
      if (ready) controller.togglePlay();
    },
    seek(seconds) {
      if (ready) controller.seek(Math.floor(seconds));
    },
    get info() {
      return {};
    },
    get duration() {
      return state.duration / 1000 || 0;
    },
    get time() {
      return state.position / 1000 || 0;
    },
    get paused() {
      return state.isPaused;
    },
  };
}
