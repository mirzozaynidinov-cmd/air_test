#!/usr/bin/env python3
"""
Extract MCQ questions from PPL EU Official Quizlet-export PDFs.

Each page has two columns:
  - One column: question + correct answer only (1 Q line)
  - Other column: question + all options (4 Q lines)
We auto-detect the true column gap (wider than page midpoint),
extract blocks from each column, then pair them up.

Critical fix: numbered question lines ("N. text") after an answer section
are treated as new-block starts, not answer continuations.
"""

import pdfplumber, json, re, os
from collections import Counter

PDF_FILES = {
    "Aircraft General Knowledge": "/Users/a123/Downloads/ Aircraft General Knowledge.pdf",
    "Air Law":                    "/Users/a123/Downloads/Air Law.pdf",
    "Communication":              "/Users/a123/Downloads/Comminication.pdf",
    "Human Performance":          "/Users/a123/Downloads/Human Performance and Limitations.pdf",
    "Meteorology":                "/Users/a123/Downloads/Meteorology.pdf",
    "Navigation":                 "/Users/a123/Downloads/Navigation.pdf",
    "Operational Procedures":     "/Users/a123/Downloads/Operational Procedures.pdf",
    "Principles of Flight":       "/Users/a123/Downloads/Princeples of Fligth (aeroplane).pdf",
}

NOISE_RE = re.compile(
    r'(PPL EU Official|quizlet\.com|Siehe Anlage|\(cid:\d+\)|^\d+\s*/\s*\d+$)', re.I
)
POINT_RE = re.compile(r'\(1[,.]00\s*P\.?\)?')
NUM_Q_RE = re.compile(r'^\d+\.\s+[A-Z\"\']')   # numbered question: "12. Which..." or "3. "What..."


# ── Auto-detect column boundary ───────────────────────────────────────────────

def detect_col_boundary(page):
    """
    Find the right-edge of the left column (= where the right column starts).

    Strategy: look for a 'clear' inter-column gap — a run of ≥5 consecutive
    10-px x-buckets with very low word density (≤2 words each).  Wide gaps
    like Communication's 80-px gutter are detected; narrow within-column dips
    are ignored, and the plain page midpoint is returned as the fallback.
    """
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if not words:
        return page.width / 2

    pw = page.width
    bsz = 10
    counts = Counter(int(w['x0'] / bsz) for w in words)

    lo = int(pw * 0.25 / bsz)
    hi = int(pw * 0.75 / bsz)

    best_end, best_len = -1, 0
    run_start, run_len = lo, 0

    for i in range(lo, hi + 1):
        if counts.get(i, 0) <= 2:
            if run_len == 0:
                run_start = i
            run_len += 1
            if run_len > best_len:
                best_len = run_len
                best_end = i          # last bucket in the gap
        else:
            run_len = 0

    # Only use detected gap if it's 50 px wide (≥5 buckets) — filters out
    # narrow within-column density dips.
    if best_len >= 5:
        return (best_end + 1) * bsz  # use the END of the gap as boundary

    return pw / 2


# ── Text extraction ───────────────────────────────────────────────────────────

def page_to_columns(page, forced_mid=None):
    """Split page into left/right column line lists using detected gap."""
    words = page.extract_words(x_tolerance=3, y_tolerance=3)
    if not words:
        return [], []

    mid = forced_mid if forced_mid is not None else detect_col_boundary(page)

    # Fix merged "wordQ" artifacts: pdfplumber sometimes merges the right-column
    # "Q" marker with the last word of the left column (e.g. "suchQ", "circumstancesQ").
    # Also fix "QWord" merges at the start (e.g. "QV" from "Q Veering").
    # Split them so the Q marker stays in the left column.
    fixed = []
    for w in words:
        if re.search(r'[a-z°.,!?]Q$', w['text']) and w['x0'] < mid:
            fixed.append({**w, 'text': w['text'][:-1]})                      # word without Q
            fixed.append({**w, 'text': 'Q', 'x0': mid + 1, 'x1': mid + 8}) # phantom Q in right col
        elif (re.match(r'^Q[A-Z]', w['text'])
              and not re.match(r'^Q[A-Z]{2}$', w['text'])  # skip 3-char Q codes: QNH, QFE, …
              and w['x0'] < mid):
            # Q answer marker merged with first letter of the answer word
            fixed.append({**w, 'text': 'Q', 'x1': w['x0'] + 8})
            fixed.append({**w, 'text': w['text'][1:], 'x0': w['x0'] + 9})
        else:
            fixed.append(w)
    words = fixed

    words.sort(key=lambda w: (w['top'], w['x0']))

    footer_y = page.height - 30  # skip page numbers / footer noise

    left_rows, right_rows = {}, {}
    for w in words:
        if w['top'] < 55 or w['top'] > footer_y:   # skip header & footer
            continue
        y = round(w['top'] / 5) * 5
        if w['x0'] < mid:
            left_rows.setdefault(y, []).append((w['x0'], w['text']))
        else:
            right_rows.setdefault(y, []).append((w['x0'], w['text']))

    # Sort by x0 within each row bucket — guards against tiny float-top differences
    # that make the (top, x0) word-sort put wordQ-split words before their row peers.
    left_lines  = [' '.join(t for _, t in sorted(v)) for _, v in sorted(left_rows.items())]
    right_lines = [' '.join(t for _, t in sorted(v)) for _, v in sorted(right_rows.items())]
    return left_lines, right_lines


# ── Block parsing ─────────────────────────────────────────────────────────────

def lines_to_blocks(lines):
    """
    Parse column lines into question blocks {question, answers}.

    Terminators that close the current block and start a new one:
      1. '(1,00 P.)' marker followed by the next question text
      2. A numbered question line 'N. Text...' appearing after answers
         (indicates the next question starts directly, without a marker)
    """
    blocks = []
    q_lines, answers = [], []

    def save():
        if q_lines and answers:
            # Join lines, collapsing hyphenated line-breaks
            q = ''
            for part in q_lines:
                if q.endswith('-'):
                    q = q[:-1] + part
                elif q:
                    q += ' ' + part
                else:
                    q = part
            q = re.sub(POINT_RE, '', q)
            q = re.sub(r'^\d+\.\s+', '', q).strip()
            q = re.sub(r'\s+', ' ', q).strip()
            if q:
                blocks.append({
                    'question': q,
                    'answers': [re.sub(r'\s+', ' ', a).strip() for a in answers],
                })

    for line in lines:
        line = line.strip()
        if not line or NOISE_RE.search(line):
            continue

        # Hyphenated join to previous line
        if q_lines and q_lines[-1].endswith('-') and not POINT_RE.search(line):
            q_lines[-1] = q_lines[-1][:-1] + line
            continue
        if answers and answers[-1].endswith('-'):
            answers[-1] = answers[-1][:-1] + line
            continue

        has_marker = bool(POINT_RE.search(line))

        if has_marker:
            if answers:
                # End of block: save it, start new question from remainder of this line
                q_text = re.sub(r'^\d+\.\s+', '',
                                re.sub(POINT_RE, '', line).strip()).strip()
                # If the remainder starts with lowercase it's a trailing word of the
                # current question (e.g. "…departure of a heavy aeroplane? (1,00 P.)").
                # Append it to the current question before saving, don't start a new block.
                if q_text and q_text[0].islower():
                    q_lines.append(q_text)
                    save()
                    q_lines, answers = [], []
                else:
                    save()
                    q_lines = [q_text] if q_text else []
                    answers = []
            else:
                # Marker ends accumulated question text; wait for Q lines
                q_text = re.sub(r'^\d+\.\s+', '',
                                re.sub(POINT_RE, '', line).strip()).strip()
                if q_text:
                    q_lines.append(q_text)

        elif re.match(r'^Q\s', line):
            ans = line[2:].strip()
            if ans:
                answers.append(ans)

        elif answers and NUM_Q_RE.match(line):
            # Numbered question start after answers → end block, begin next
            save()
            q_text = re.sub(r'^\d+\.\s+', '', line).strip()
            q_lines = [q_text]
            answers = []

        else:
            if answers:
                # Decide: answer word-wrap (lowercase/short) or next question (uppercase/long)?
                # Single-answer columns have short answers that rarely wrap.
                # Multi-answer columns have options that may wrap, but question text
                # is always longer and starts with an uppercase letter.
                min_len = 12 if len(answers) == 1 else 26
                is_new_q = len(line) > min_len and line[0].isupper()
                if is_new_q:
                    save()
                    q_lines = [line]
                    answers = []
                else:
                    # Word-wrap continuation of last answer
                    answers[-1] += ' ' + line
            else:
                # No answers yet: accumulating question text.
                # Exception: fill-in-the-blank questions end with "..." in the (1,00 P.)
                # line and their single correct answer follows WITHOUT a Q prefix (common
                # in right-column answer-key columns). Treat a lowercase-starting line
                # that immediately follows such a question as the answer.
                q_so_far = ' '.join(q_lines)
                if (q_lines and q_so_far.rstrip().endswith('...')
                        and line and line[0].islower()):
                    answers.append(line)
                else:
                    q_lines.append(line)

    save()
    return blocks


# ── Similarity & matching ─────────────────────────────────────────────────────

def norm(t):
    t = re.sub(r'\s+', ' ', t.lower().strip().rstrip('.'))
    t = re.sub(r'[,;:!?]', '', t)  # strip mid-word punctuation so "weight," == "weight"
    return t

def overlap_sim(a, b):
    """Overlap coefficient — good for truncated text."""
    wa = set(norm(a).split())
    wb = set(norm(b).split())
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / min(len(wa), len(wb))

def _is_formula(text):
    """True if text looks like a raw calculation block rather than a real question."""
    return text.count('=') > 2

def _merge_split_right_blocks(blocks):
    """Merge consecutive (1-answer, 2-answer) pairs in right-column blocks.

    When a right-column option line lacks its Q prefix, lines_to_blocks prematurely
    terminates the current block (1 answer captured) and starts a new one whose
    'question' is actually the missing answer option, with the remaining 2 options
    as its answers.  Detect this pattern and reassemble the original 4-answer block.
    """
    merged = []
    i = 0
    while i < len(blocks):
        b = blocks[i]
        nxt = blocks[i + 1] if i + 1 < len(blocks) else None
        if (nxt is not None
                and len(b['answers']) == 1
                and '?' in b['question']
                and len(nxt['answers']) == 2
                and '?' not in nxt['question']
                and len(nxt['question']) > 30):
            merged.append({
                'question': b['question'],
                'answers': b['answers'] + [nxt['question']] + nxt['answers'],
            })
            i += 2
        else:
            merged.append(b)
            i += 1
    return merged


def build_questions(all_blocks):
    singles = [b for b in all_blocks
               if len(b['answers']) == 1 and not _is_formula(b['question'])]
    # 2-answer blocks are usually corrupted singles (e.g. a stray Q-answer from the
    # next question gets appended). Include them using only the first answer.
    two_ans = [{'question': b['question'], 'answers': [b['answers'][0]]}
               for b in all_blocks
               if len(b['answers']) == 2 and not _is_formula(b['question'])]
    singles = singles + two_ans
    multis  = [b for b in all_blocks if len(b['answers']) >= 3]

    # Collect all candidate (score, single_idx, multi_idx) triples
    candidates = []
    for si, s in enumerate(singles):
        cn = norm(s['answers'][0])
        for mi, m in enumerate(multis):
            sim = overlap_sim(s['question'], m['question'])
            if sim < 0.3:
                continue
            opt_score = max(overlap_sim(cn, norm(o)) for o in m['answers'])
            score = sim * 0.7 + opt_score * 0.3
            candidates.append((score, si, mi))

    # Sort descending so the highest-confidence pair claims its slot first
    candidates.sort(reverse=True)

    used_s, used_m = set(), set()
    questions = []

    for score, si, mi in candidates:
        if si in used_s or mi in used_m:
            continue
        used_s.add(si)
        used_m.add(mi)

        s, m = singles[si], multis[mi]
        cn = norm(s['answers'][0])
        opts = m['answers']
        correct_idx = max(
            range(len(opts)),
            key=lambda j: overlap_sim(cn, norm(opts[j]))
        )

        q_text = (m['question'] if len(m['question']) >= len(s['question'])
                  else s['question'])

        if len(q_text) >= 8:
            questions.append({
                'question': q_text,
                'options':  opts,
                'correct':  correct_idx,
            })

    return questions


# ── Human Performance (separate format) ──────────────────────────────────────

def parse_hp(path):
    """
    Format: N. - [CORRECT]   [QUESTION TEXT]
              - option line
              - option line
    Improved: Better handle hyphenated correct answers and multi-line questions.
    """
    all_lines = []
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            words = page.extract_words(x_tolerance=3, y_tolerance=3)
            if not words:
                continue
            words.sort(key=lambda w: (w['top'], w['x0']))
            row, cy = [], None
            for w in words:
                if cy is None or abs(w['top'] - cy) <= 4:
                    row.append(w['text'])
                    cy = w['top']
                else:
                    all_lines.append(' '.join(row))
                    row, cy = [w['text']], w['top']
            if row:
                all_lines.append(' '.join(row))

    cleaned = []
    for l in all_lines:
        l = l.strip()
        if not l or NOISE_RE.search(l):
            continue
        # Join hyphenated lines only if the continuation doesn't start with '- '
        # (which would make it a new option line)
        if cleaned and cleaned[-1].endswith('-') and not l.startswith('- '):
            cleaned[-1] = cleaned[-1][:-1] + l
        else:
            cleaned.append(l)

    questions = []
    i = 0
    while i < len(cleaned):
        m = re.match(r'^(\d+)\.\s*-\s+(.+)$', cleaned[i])
        if m:
            rest = m.group(2)
            # Try to find the question keyword to split correct answer from question
            qm = re.search(r'\b(What|Which|How|In |When|Where|The |An |A |During|Why)\b', rest)
            if qm and qm.start() > 2:
                # Split before the keyword
                correct = rest[:qm.start()].strip()
                q_text  = rest[qm.start():].strip()
                # Strip trailing dash from correct answer if hyphenated
                correct = correct.rstrip('-').strip()
            else:
                # Fallback: try to split by multiple spaces
                parts = re.split(r'\s{2,}', rest, 1)
                if len(parts) == 2:
                    correct, q_text = parts[0].strip(), parts[1].strip()
                else:
                    i += 1
                    continue

            # Collect options and possibly multi-line question text
            q_lines = [q_text]
            opts = []
            i += 1
            while i < len(cleaned):
                ol = cleaned[i]
                # Next question marker
                if re.match(r'^\d+\.\s*-', ol):
                    break
                # Option line
                elif re.match(r'^-\s+\S', ol):
                    opt_text = ol[2:].strip()
                    # Clean up hyphens in option text (e.g., "Introverted- unstable" -> "Introverted unstable")
                    opt_text = re.sub(r'-\s+', ' ', opt_text)
                    opts.append(opt_text)
                # Question continuation (no leading dash, not empty)
                elif ol and not ol.startswith('-'):
                    q_lines.append(ol)
                i += 1

            q_text = ' '.join(q_lines).strip()

            if opts and correct and q_text and len(opts) >= 2:
                cn = norm(correct)
                cidx = next(
                    (j for j, o in enumerate(opts) if cn in norm(o)), 0
                )
                questions.append({'question': q_text, 'options': opts, 'correct': cidx})
        else:
            i += 1

    return questions


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    all_data = {}

    for category, path in PDF_FILES.items():
        if not os.path.exists(path):
            print(f"  MISSING: {path}")
            all_data[category] = []
            continue

        print(f"Processing: {category}...")

        if category == "Human Performance":
            qs = parse_hp(path)
        else:
            # Detect column boundary once per document (some pages have noisy gaps).
            # Only override the default (page.width/2) if a non-default boundary
            # appears consistently (≥3 pages) AND is far from center (>20 px).
            doc_mid = None
            with pdfplumber.open(path) as pdf:
                pw = pdf.pages[0].width if pdf.pages else 612
                all_bounds = [detect_col_boundary(p) for p in pdf.pages]
            far_non_default = [b for b in all_bounds if abs(b - pw / 2) > 20]
            stable = [b for b in far_non_default if far_non_default.count(b) >= 3]
            if stable:
                doc_mid = Counter(stable).most_common(1)[0][0]

            # Combine ALL pages before parsing — fixes blocks that span page boundaries
            all_left, all_right = [], []
            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    left_lines, right_lines = page_to_columns(page, forced_mid=doc_mid)
                    all_left  += left_lines
                    all_right += right_lines
            right_blocks = lines_to_blocks(all_right)
            right_blocks = _merge_split_right_blocks(right_blocks)
            all_blocks = lines_to_blocks(all_left) + right_blocks

            qs = build_questions(all_blocks)

        def ok(q):
            if not q['question'] or not (q['question'][0].isupper() or q['question'][0].isdigit()):
                return False
            if len(q['question']) < 8:
                return False
            if len(q['options']) < 3:
                return False
            if _is_formula(q['question']):
                return False
            return True

        qs = [q for q in qs if ok(q)]

        # Dedup: remove only if BOTH question text AND correct answer are the same.
        # Same question stem with different options = distinct questions, keep both.
        seen, unique = [], []
        for q in qs:
            qn = norm(q['question'])
            cn = norm(q['options'][q['correct']])
            is_dup = any(
                overlap_sim(qn, sq) > 0.95 and overlap_sim(cn, sc) > 0.8
                for sq, sc in seen
            )
            if not is_dup:
                seen.append((qn, cn))
                unique.append(q)
        qs = unique

        n_s = sum(1 for b in all_blocks if len(b['answers']) == 1)
        n_m = sum(1 for b in all_blocks if len(b['answers']) >= 3)
        print(f"  → {len(qs)} questions  "
              f"(blocks: {len(all_blocks)}, singles={n_s}, multis={n_m})")
        all_data[category] = qs

    output = ("const QUIZ_DATA = "
              + json.dumps(all_data, indent=2, ensure_ascii=False)
              + ";\n")
    with open('/Users/a123/Desktop/airTest/questions.js', 'w', encoding='utf-8') as f:
        f.write(output)

    total = sum(len(v) for v in all_data.values())
    print(f"\n{'─'*54}")
    print(f"TOTAL: {total} questions")
    for cat, qs in all_data.items():
        print(f"  {cat}: {len(qs)}")


if __name__ == '__main__':
    main()
