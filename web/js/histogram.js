export function drawHistogram(canvas, histData, loPct = 2.0, hiPct = 99.8) {
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = "#080d17";
  ctx.fillRect(0, 0, w, h);

  if (!histData || !histData.counts || histData.counts.length === 0) {
    ctx.fillStyle = "#64748b";
    ctx.font = "11px sans-serif";
    ctx.fillText("暂无直方图", 10, h / 2 + 4);
    return;
  }

  const counts = histData.counts;
  const maxLog = Math.max(...counts.map((c) => Math.log10(c + 1)), 1e-6);
  const barW = w / counts.length;

  ctx.fillStyle = "#3b82f6";
  for (let i = 0; i < counts.length; i++) {
    const barH = (Math.log10(counts[i] + 1) / maxLog) * (h - 8);
    ctx.fillRect(i * barW, h - barH, Math.max(barW, 1), barH);
  }

  // 绘制当前拉伸百分位参考线
  const loX = (Math.max(0, Math.min(100, loPct)) / 100) * w;
  const hiX = (Math.max(0, Math.min(100, hiPct)) / 100) * w;
  ctx.strokeStyle = "#facc15";
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(loX, 0);
  ctx.lineTo(loX, h);
  ctx.moveTo(hiX, 0);
  ctx.lineTo(hiX, h);
  ctx.stroke();
}
