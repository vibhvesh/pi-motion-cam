/* Pi Motion Cam web — responsive layout helper (own module). On narrow screens the long status line moves from the
 * header to just below the video, so the header never squeezes it into a one-character column. Desktop unchanged. */
(() => {
  const mq = matchMedia('(max-width: 600px)');
  const st = document.getElementById('status'), header = document.querySelector('header'), stage = document.getElementById('stage');
  function place() {
    if (mq.matches) { if (st.parentNode !== stage.parentNode) stage.after(st); st.classList.add('below'); st.after(document.getElementById('liveStats')); }
    else if (st.parentNode !== header) { header.appendChild(st); st.classList.remove('below'); stage.parentNode.appendChild(document.getElementById('liveStats')); }
  }
  mq.addEventListener ? mq.addEventListener('change', place) : mq.addListener(place);
  place();
})();
