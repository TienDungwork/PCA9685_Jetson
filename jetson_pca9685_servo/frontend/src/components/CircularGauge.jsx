import './CircularGauge.css';

export default function CircularGauge({ angle, minAngle = 0, maxAngle = 180, size = 100, released = false }) {
  const radius = 38;
  const circumference = 2 * Math.PI * radius;
  const normalizedAngle = Math.max(minAngle, Math.min(maxAngle, angle ?? minAngle));
  const progress = (normalizedAngle - minAngle) / (maxAngle - minAngle);
  const dashOffset = circumference * (1 - progress * 0.75); // 270 degree arc = 0.75

  // Rotation to start from bottom-left (135 degrees)
  const startRotation = 135;

  // Needle angle: maps 0-1 progress to 0-270 degrees from startRotation
  const needleAngle = startRotation + progress * 270;

  return (
    <div className={`gauge ${released ? 'gauge-released' : ''}`} style={{ width: size, height: size }}>
      <svg viewBox="0 0 100 100" className="gauge-svg">
        {/* Background arc */}
        <circle
          className="gauge-bg"
          cx="50" cy="50" r={radius}
          fill="none"
          strokeWidth="6"
          strokeDasharray={circumference}
          strokeDashoffset={circumference * 0.25}
          strokeLinecap="round"
          transform={`rotate(${startRotation} 50 50)`}
        />
        {/* Progress arc */}
        <circle
          className="gauge-progress"
          cx="50" cy="50" r={radius}
          fill="none"
          strokeWidth="6"
          strokeDasharray={circumference}
          strokeDashoffset={dashOffset}
          strokeLinecap="round"
          transform={`rotate(${startRotation} 50 50)`}
        />
        {/* Center dot */}
        <circle cx="50" cy="50" r="3" className="gauge-center" />
        {/* Needle */}
        <line
          x1="50" y1="50"
          x2="50" y2="18"
          className="gauge-needle"
          transform={`rotate(${needleAngle} 50 50)`}
        />
      </svg>
      <div className="gauge-value">
        <span className="gauge-number">{released ? '—' : Math.round(normalizedAngle)}</span>
        <span className="gauge-unit">°</span>
      </div>
    </div>
  );
}
