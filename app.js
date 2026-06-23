/* ── PPL Exam Trainer · app.js ─────────────────────── */

const CATEGORIES = [
  { key: 'Aircraft General Knowledge', icon: '🔧', color: '#448aff' },
  { key: 'Air Law',                    icon: '⚖️',  color: '#ff6d00' },
  { key: 'Communication',              icon: '📡', color: '#00e676' },
  { key: 'Human Performance',          icon: '🧠', color: '#e040fb' },
  { key: 'Meteorology',                icon: '🌤️', color: '#00b0ff' },
  { key: 'Navigation',                 icon: '🧭', color: '#ffab00' },
  { key: 'Operational Procedures',     icon: '📋', color: '#69f0ae' },
  { key: 'Principles of Flight',       icon: '✈️',  color: '#ff5252' },
];

const LETTERS = ['A', 'B', 'C', 'D', 'E'];

// ── State ────────────────────────────────────────────
let quiz = {
  questions:   [],
  index:       0,
  score:       0,
  correct:     0,
  streak:      0,
  answered:    false,
  categoryKey: '',
};
let lastCategory = null;
let sessionLimit = 40; // default 40 questions

// ── Helpers ──────────────────────────────────────────
function shuffle(arr) {
  const a = [...arr];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

function showScreen(id) {
  document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
  document.getElementById(id).classList.add('active');
}

function getTotalCount() {
  return Object.values(QUIZ_DATA).reduce((s, arr) => s + arr.length, 0);
}

// ── Home Screen ──────────────────────────────────────
function initHome() {
  // Total stats
  const total = getTotalCount();
  const cats  = Object.values(QUIZ_DATA).filter(a => a.length > 0).length;
  document.getElementById('home-stats').innerHTML = `
    <div class="stat-item">
      <div class="stat-value">${total}</div>
      <div class="stat-lbl">Questions</div>
    </div>
    <div class="stat-item">
      <div class="stat-value">${cats}</div>
      <div class="stat-lbl">Subjects</div>
    </div>
  `;

  // Category cards
  const grid = document.getElementById('category-grid');
  grid.innerHTML = '';
  CATEGORIES.forEach(cat => {
    const qs = QUIZ_DATA[cat.key] || [];
    if (!qs.length) return;

    const card = document.createElement('div');
    card.className = 'cat-card';
    card.style.setProperty('--cat-color', cat.color);
    card.innerHTML = `
      <div class="cat-icon">${cat.icon}</div>
      <div class="cat-name">${cat.key}</div>
      <div class="cat-count">${qs.length} questions</div>
      <div class="cat-bar"><div class="cat-bar-fill" style="background:${cat.color}; width:0%"></div></div>
    `;
    card.addEventListener('click', () => startQuiz(cat.key));
    grid.appendChild(card);
  });

  document.getElementById('btn-all').onclick = () => startQuiz(null);
  document.getElementById('btn-shuffle').onclick = () => startQuiz(null, true);

  // Session length picker
  document.querySelectorAll('.sess-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.sess-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      sessionLimit = parseInt(btn.dataset.n) || 0;
    });
  });

  showScreen('screen-home');
}

// ── Start Quiz ───────────────────────────────────────
function startQuiz(categoryKey, fullShuffle = false) {
  let pool = [];
  if (categoryKey) {
    pool = (QUIZ_DATA[categoryKey] || []).map(q => ({ ...q, _cat: categoryKey }));
  } else {
    CATEGORIES.forEach(c => {
      (QUIZ_DATA[c.key] || []).forEach(q => pool.push({ ...q, _cat: c.key }));
    });
  }

  if (!pool.length) return;

  // Apply session limit
  pool = shuffle(pool);
  if (sessionLimit > 0 && pool.length > sessionLimit) {
    pool = pool.slice(0, sessionLimit);
  }

  // Shuffle options within each question, keeping correct answer tracked
  pool = pool.map(q => {
    const opts = q.options.map((text, i) => ({ text, isCorrect: i === q.correct }));
    const shuffled = shuffle(opts);
    return {
      question: q.question,
      options:  shuffled.map(o => o.text),
      correct:  shuffled.findIndex(o => o.isCorrect),
      _cat:     q._cat,
    };
  });

  quiz = {
    questions:   pool,
    index:       0,
    score:       0,
    correct:     0,
    streak:      0,
    answered:    false,
    categoryKey: categoryKey || 'All Categories',
  };
  lastCategory = categoryKey;

  showScreen('screen-quiz');
  renderQuestion();
}

// ── Quiz: Render Question ────────────────────────────
function renderQuestion() {
  const q   = quiz.questions[quiz.index];
  const n   = quiz.questions.length;
  const pct = Math.round((quiz.index / n) * 100);

  // Header
  const catInfo = CATEGORIES.find(c => c.key === q._cat);
  document.getElementById('quiz-category-label').textContent =
    (catInfo ? catInfo.icon + ' ' : '') + (q._cat || quiz.categoryKey);
  document.getElementById('quiz-score-display').textContent = quiz.score + ' pts';

  // Progress
  document.getElementById('progress-bar').style.width = pct + '%';
  document.getElementById('progress-label').textContent =
    (quiz.index + 1) + ' / ' + n;

  // Question
  document.getElementById('q-number').textContent =
    'Q' + (quiz.index + 1);
  document.getElementById('q-text').textContent = q.question;

  // Options
  const grid = document.getElementById('options-grid');
  grid.innerHTML = '';
  q.options.forEach((opt, i) => {
    const btn = document.createElement('button');
    btn.className = 'option-btn';
    btn.innerHTML = `
      <span class="option-letter">${LETTERS[i]}</span>
      <span class="option-text">${opt}</span>
    `;
    btn.addEventListener('click', () => selectOption(i));
    grid.appendChild(btn);
  });

  // Footer hidden
  const footer = document.getElementById('quiz-footer');
  footer.style.display = 'none';
  quiz.answered = false;
}

// ── Quiz: Handle Answer ───────────────────────────────
function selectOption(selectedIdx) {
  if (quiz.answered) return;
  quiz.answered = true;

  const q       = quiz.questions[quiz.index];
  const correct = q.correct;
  const isRight = selectedIdx === correct;

  // Mark buttons
  const btns = document.querySelectorAll('.option-btn');
  btns.forEach((btn, i) => {
    btn.disabled = true;
    if (i === correct)     btn.classList.add('correct');
    if (i === selectedIdx && !isRight) btn.classList.add('wrong');
  });

  // Score & streak
  if (isRight) {
    quiz.streak++;
    const bonus = quiz.streak >= 3 ? quiz.streak : 1;
    quiz.score += 10 * bonus;
    quiz.correct++;
  } else {
    quiz.streak = 0;
  }
  document.getElementById('quiz-score-display').textContent = quiz.score + ' pts';

  // Streak display
  const streakEl  = document.getElementById('streak-counter');
  const streakNum = document.getElementById('streak-num');
  if (quiz.streak >= 2) {
    streakEl.style.display = 'block';
    streakNum.textContent  = quiz.streak;
  } else {
    streakEl.style.display = 'none';
  }

  // Feedback
  const footer = document.getElementById('quiz-footer');
  const bar    = document.getElementById('feedback-bar');
  const icon   = document.getElementById('feedback-icon');
  const msg    = document.getElementById('feedback-msg');

  if (isRight) {
    bar.className = 'feedback-bar correct-fb';
    icon.textContent = '✓';
    msg.textContent  = 'Correct!';
  } else {
    bar.className = 'feedback-bar wrong-fb';
    icon.textContent = '✗';
    msg.textContent  = 'Correct: ' + q.options[correct];
  }

  footer.style.display = 'flex';

  // Auto-scroll to footer
  setTimeout(() => {
    footer.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  }, 100);
}

// ── Quiz: Next Question ───────────────────────────────
document.getElementById('btn-next').addEventListener('click', () => {
  quiz.index++;
  if (quiz.index >= quiz.questions.length) {
    showResults();
  } else {
    renderQuestion();
    // Scroll back to top
    document.getElementById('screen-quiz').scrollTo({ top: 0, behavior: 'smooth' });
  }
});

// ── Back Button ───────────────────────────────────────
document.getElementById('btn-back').addEventListener('click', () => {
  if (confirm('Exit quiz? Progress will be lost.')) {
    initHome();
  }
});

// ── Results ───────────────────────────────────────────
function showResults() {
  const total  = quiz.questions.length;
  const pct    = Math.round((quiz.correct / total) * 100);
  const grade  = pct >= 80 ? 'PASS' : pct >= 60 ? 'MARGINAL' : 'FAIL';
  const gradeC = pct >= 80 ? 'good' : pct >= 60 ? 'ok' : 'bad';

  document.getElementById('score-pct').textContent = pct + '%';
  document.getElementById('score-circle').style.borderColor =
    pct >= 80 ? 'var(--green)' : pct >= 60 ? 'var(--amber)' : 'var(--red)';
  document.getElementById('score-pct').style.color =
    pct >= 80 ? 'var(--green)' : pct >= 60 ? 'var(--amber)' : 'var(--red)';

  const details = document.getElementById('score-details');
  details.innerHTML = `
    <div class="result-row">
      <span class="result-row-name">Correct Answers</span>
      <span class="result-row-val good">${quiz.correct} / ${total}</span>
    </div>
    <div class="result-row">
      <span class="result-row-name">Score</span>
      <span class="result-row-val">${quiz.score} pts</span>
    </div>
    <div class="result-row">
      <span class="result-row-name">Category</span>
      <span class="result-row-val" style="font-size:12px">${quiz.categoryKey}</span>
    </div>
    <div class="result-row">
      <span class="result-row-name">Result</span>
      <span class="result-row-val ${gradeC}">${grade}</span>
    </div>
  `;

  const badge = document.getElementById('streak-badge');
  badge.style.display = pct === 100 ? 'block' : 'none';

  showScreen('screen-results');

  document.getElementById('btn-retry').onclick = () => startQuiz(lastCategory);
  document.getElementById('btn-home').onclick  = () => initHome();

  // Scroll to top
  document.getElementById('screen-results').scrollTo({ top: 0 });
}

// ── Init ──────────────────────────────────────────────
initHome();
