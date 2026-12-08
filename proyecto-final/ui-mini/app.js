// Dashboard: recibe un resumen por ventana desde el backend (WebSocket) y lo grafica.
// Por el mismo WebSocket le manda al backend el link del video que se quiere analizar.
const WS_URL = 'ws://127.0.0.1:8000/ws/metrics';
const MAX_POINTS = 30;  // solo se muestran las últimas 30 ventanas: la memoria no crece sin límite
let ws;  // conexión actual con el backend

// Colores legibles sobre fondo oscuro
Chart.defaults.color = '#c9d1d9';
Chart.defaults.borderColor = '#243044';

const countChart = new Chart(document.getElementById('chartCount'), {
  type: 'line',
  data: {labels: [], datasets: [{label: 'Comentarios', data: [], borderColor: '#58a6ff'}]},
  options: {animation: false, scales: {y: {beginAtZero: true}}},
});

const sentimentChart = new Chart(document.getElementById('chartSent'), {
  type: 'line',
  data: {labels: [], datasets: [
    {label: 'Positivo', data: [], borderColor: '#3fb950'},
    {label: 'Neutral', data: [], borderColor: '#8b949e'},
    {label: 'Negativo', data: [], borderColor: '#f85149'},
  ]},
  options: {animation: false, scales: {y: {min: 0, max: 1}}},
});

const trendChart = new Chart(document.getElementById('chartTrend'), {
  type: 'bar',
  data: {labels: [], datasets: [{label: 'Menciones', data: [], backgroundColor: '#a371f7'}]},
  options: {animation: false, indexAxis: 'y', plugins: {legend: {display: false}}},
});

// Agrega un punto al final del gráfico y descarta el más viejo si se pasa de MAX_POINTS.
function pushPoint(chart, label, values) {
  chart.data.labels.push(label);
  chart.data.datasets.forEach((dataset, i) => dataset.data.push(values[i]));
  if (chart.data.labels.length > MAX_POINTS) {
    chart.data.labels.shift();
    chart.data.datasets.forEach((dataset) => dataset.data.shift());
  }
  chart.update();
}

function showSummary(summary) {
  const label = new Date().toLocaleTimeString();
  const s = summary.avg_sentiment;
  pushPoint(countChart, label, [summary.total_comments]);
  pushPoint(sentimentChart, label, [s.positive, s.neutral, s.negative]);

  trendChart.data.labels = summary.trending.map(([topic]) => topic);  // palabras y #hashtags
  trendChart.data.datasets[0].data = summary.trending.map(([, count]) => count);
  trendChart.update();

  const chips = summary.top_hashtags.map(([tag, count]) => {
    const span = document.createElement('span');
    span.textContent = `#${tag} (${count})`;  // textContent: el texto nunca se interpreta como HTML
    return span;
  });
  document.getElementById('chips').replaceChildren(...chips);
}

// Vacía los gráficos: se usa al cambiar de video, para no mezclar los datos del anterior.
function clearCharts() {
  for (const chart of [countChart, sentimentChart, trendChart]) {
    chart.data.labels = [];
    chart.data.datasets.forEach((dataset) => { dataset.data = []; });
    chart.update();
  }
  document.getElementById('chips').replaceChildren();
}

function showError(text) {
  document.getElementById('error').textContent = text;
}

// Muestra qué video (o canal) se está analizando, con un link para abrirlo.
function showTarget(target) {
  const url = target.type === 'channel'
    ? `https://www.youtube.com/channel/${target.id}`
    : `https://www.youtube.com/watch?v=${target.id}`;
  const link = document.createElement('a');
  link.href = url;
  link.textContent = url;
  link.target = '_blank';
  document.getElementById('target').replaceChildren('Analizando: ', link);
  showError('');
  clearCharts();
}

// Buscador: manda el link al backend, que reinicia el análisis con ese video.
document.getElementById('search').addEventListener('submit', (event) => {
  event.preventDefault();  // que el formulario no recargue la página
  if (ws.readyState === WebSocket.OPEN) {
    ws.send(document.getElementById('link').value);
  } else {
    showError('Sin conexión con el servidor');
  }
});

function connect() {
  const status = document.getElementById('status');
  ws = new WebSocket(WS_URL);
  // El primer resumen llega recién cuando se cierra la primera ventana (WINDOW_SECONDS).
  ws.onopen = () => { status.textContent = 'Conectado, esperando la primera ventana...'; };
  ws.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.error) {
      showError(message.error);
    } else if (message.target) {
      showTarget(message.target);
      status.textContent = 'Conectado, esperando la primera ventana...';
    } else {
      status.textContent = 'Conectado';
      showSummary(message);
    }
  };
  ws.onclose = () => {
    status.textContent = 'Sin conexión, reintentando...';
    setTimeout(connect, 3000);  // si el backend se reinicia, el dashboard se reconecta solo
  };
}

connect();
