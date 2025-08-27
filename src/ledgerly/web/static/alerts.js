// Live budget alerts over WebSocket. The access-token cookie authenticates the socket.
(function () {
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  let delay = 1000;

  function toast(text) {
    const box = document.getElementById("toast");
    const el = document.createElement("div");
    el.className = "toast";
    el.textContent = text;
    box.appendChild(el);
    setTimeout(() => el.remove(), 8000);
  }

  function connect() {
    const socket = new WebSocket(`${scheme}://${location.host}/ws/alerts`);
    socket.onopen = () => { delay = 1000; };
    socket.onmessage = (event) => {
      if (event.data === "pong") return;
      const msg = JSON.parse(event.data);
      if (msg.type === "budget_alert") {
        toast(`${msg.category}: ${msg.percent}% of budget used (${msg.spent} of ${msg.limit})`);
      } else if (msg.type === "receipt") {
        toast(`Receipt ${msg.id}: ${msg.status}`);
      }
    };
    socket.onclose = () => {
      setTimeout(connect, delay);
      delay = Math.min(delay * 2, 30000);
    };
    setInterval(() => socket.readyState === 1 && socket.send("ping"), 25000);
  }

  connect();
})();
