#!/usr/bin/env python3
"""Render the editable AttenDx architecture figures with only the Python standard library."""
from html import escape
from pathlib import Path

OUT = Path(__file__).resolve().parents[1]
INK = '#12233F'
MUTED = '#405571'
LINE = '#C7D4E4'
TEAL = ('#08736B', '#E9F8F4')
BLUE = ('#2458AA', '#EEF4FE')
VIOLET = ('#7146A6', '#F3EEFB')
AMBER = ('#865013', '#FFF5E4')
SLATE = (INK, '#F0F4FA')


class Figure:
    def __init__(self, title, description, width, height, number):
        self.w, self.h = width, height
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>',
            '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto" markerUnits="userSpaceOnUse"><path d="M0 0 8 4 0 8Z" fill="#586F8C"/></marker></defs>',
        ]
        self.rect(1, 1, width-2, height-2, '#FFFFFF', LINE, 18)
        self.text(26, 30, f'ATTENDX  /  {number}', 11, TEAL[0], 700, spacing=1.7)
        self.text(26, 62, title, 26, INK, 700)
        self.text(26, 84, description, 13, MUTED)

    def rect(self, x, y, w, h, fill, stroke='none', r=12):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}"/>')

    def text(self, x, y, label, size, color=INK, weight=400, anchor='start', spacing=0):
        self.parts.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="DejaVu Sans, sans-serif" font-size="{size}" font-weight="{weight}" letter-spacing="{spacing}" fill="{color}">{escape(label)}</text>')

    def path(self, path, color='#586F8C', width=1.7, arrow=False, dashed=False):
        extra = (' marker-end="url(#arrow)"' if arrow else '') + (' stroke-dasharray="5 4"' if dashed else '')
        self.parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"{extra}/>')

    def icon(self, x, y, kind, color):
        icons = {
            'wave': 'M1 12h4l3-8 5 16 4-10 2 2h4',
            'scan': 'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5M8 12c0-5 8-5 8 0s-8 5-8 0Z',
            'task': 'M8 5H5v16h14V5h-3M8 3h8v4H8Zm0 9h8m-8 4h8',
            'group': 'M10 7a3 3 0 1 0-6 0 3 3 0 1 0 6 0Zm10 0a3 3 0 1 0-6 0 3 3 0 1 0 6 0ZM2 20v-3a5 5 0 0 1 10 0v3m1-4a5 5 0 0 1 9 1v3',
            'layers': 'M2 8 12 3l10 5-10 5Zm0 4 10 5 10-5M2 16l10 5 10-5',
            'screen': 'M2 4h20v14H2Zm0 4h20m-10 10v3m-5 0h10',
            'chat': 'M21 11a9 7 0 0 1-13 6l-5 3 1-6c-4-6 2-10 8-10 5 0 9 3 9 7Z',
            'check': 'M4 12l5 5L20 6',
        }
        self.parts.append(f'<g transform="translate({x} {y})">')
        self.path(icons[kind], color, 1.7)
        self.parts.append('</g>')

    def card(self, x, y, w, h, title, lines, theme=SLATE, icon=None):
        accent, fill = theme
        self.rect(x, y, w, h, fill)
        if icon:
            self.icon(x+13, y+10, icon, accent)
        self.text(x+(45 if icon else 14), y+27, title, 15, accent, 700)
        for i, line in enumerate(lines):
            self.text(x+14, y+48+i*19, line, 13)

    def band(self, x, y, w, h, tag, title, subtitle):
        self.rect(x, y, w, h, INK)
        self.text(x+15, y+22, tag, 10, '#8DE0D1', 700, spacing=1.2)
        self.text(x+15, y+47, title, 17, '#FFFFFF', 700)
        self.text(x+15, y+67, subtitle, 12, '#DFE9F7')

    def note(self, y, label):
        self.path(f'M26 {y-19} H{self.w-26}', LINE, 1)
        self.text(26, y, label, 12, MUTED)

    def save(self, name):
        (OUT / f'{name}.svg').write_text('\n'.join(self.parts + ['</svg>', '']), encoding='utf-8')


def workflow():
    f = Figure('Research workflow', 'From matched Healthy Brain Network records to a frozen research model.', 760, 593, '01')
    f.card(26, 102, 708, 63, 'Matched cohort  ·  390 participants', ['Resting-state EEG  /  Structural MRI  /  Original cognitive measures'], TEAL, 'group')
    f.path('M380 165 V181 H257 V196', arrow=True)
    f.path('M380 181 H621 V196', arrow=True)
    f.card(26, 196, 462, 63, 'Development  ·  310 participants', ['266 ADHD  /  44 NoDX'], BLUE)
    f.card(508, 196, 226, 63, 'Historical cohort  ·  80', ['69 ADHD  /  11 NoDX'], AMBER)
    f.path('M257 259 V277', arrow=True)
    f.card(26, 277, 462, 82, 'Train with development data', ['Extract modality features and fit four classifiers.', 'Fit fusion, calibration and cutoff within training splits.'], BLUE)
    f.path('M257 359 V375 H137 V392', arrow=True)
    f.path('M257 375 H369 V392', arrow=True)
    f.card(26, 392, 222, 100, 'Held-out estimates', ['Two repeats of three', 'outer folds. Aggregate', 'participant decision margins.'])
    f.card(264, 392, 224, 100, 'Freeze AMFN Model 3', ['Fit eight members using', 'development data. Store', 'transforms, weights and cutoff.'], TEAL)
    f.path('M621 259 V392', dashed=True, arrow=True)
    f.path('M488 447 H508', arrow=True)
    f.card(508, 392, 226, 100, 'Historical evaluation', ['Apply the frozen model.', 'The historical cohort informed', 'model selection.'], AMBER)
    f.path('M376 492 V513', arrow=True)
    f.card(264, 513, 224, 43, 'Research application', [], TEAL, 'screen')
    f.note(578, 'Scope: retrospective cohort evaluation; no independent external validation.')
    f.save('research-workflow')


def model():
    f = Figure('AMFN Model 3', 'Three modality scores feed a single frozen research classification.', 874, 498, '02')
    cols = [
        (26, 'Resting-state EEG', TEAL, 'wave',
         ['37 eyes-closed spectral features', 'Impute, scale and flag missingness', 'Residual classifier with linear skip'],
         ['Average eight member scores.']),
        (306, 'Structural MRI', BLUE, 'scan',
         ['T1 gray matter + scan metadata', 'Select 256 adjusted voxels', 'Two logistic regressions'],
         ['75% metadata-only score', '+ 25% voxel-and-metadata score']),
        (586, 'Cognitive performance', VIOLET, 'task',
         ['Five attention-task features', 'Original Flanker + Card Sort', 'Attention-only and combined fits'],
         ['Average eight scores per classifier,', 'then average the two classifiers.']),
    ]
    for x, title, theme, icon, lines, scores in cols:
        f.card(x, 105, 262, 111, title, lines, theme, icon)
        f.path(f'M{x+131} 216 V232', arrow=True)
        f.card(x, 232, 262, 82, 'Modality score', scores, theme)
    f.path('M157 314 V330 H437 M717 314 V330 H437 M437 314 V347', arrow=False)
    f.path('M437 330 V347', arrow=True)
    f.band(26, 347, 822, 82, 'SCORE-LEVEL FUSION', 'Learned weights → Standardization → Calibration → Frozen cutoff',
           'The cutoff maps the calibrated study score to an ADHD-associated or NoDX-associated pattern.')
    f.note(475, 'The MRI score is also averaged over eight members. See the README for exact transforms and cutoff.')
    f.save('model-architecture')


def system():
    f = Figure('AttenDx system architecture', 'The scientific pipeline and Amoeba’s general chat follow separate paths.', 834, 551, '03')
    f.card(26, 102, 782, 67, 'Browser workspace  /  React on Vercel',
           ['Consent, uploads, cognitive tasks, reports and the Amoeba panel'], TEAL, 'screen')
    f.path('M417 169 V188', arrow=True)
    f.card(26, 188, 782, 67, 'Authenticated application API',
           ['Vercel gateway → private FastAPI service on Hugging Face'], SLATE, 'layers')
    for x in (150, 417, 684):
        f.path(f'M417 255 V273 H{x} V291', arrow=True)
    f.card(26, 291, 248, 108, 'Scientific processing', ['Scientific worker + ZeroGPU', 'Validate and prepare inputs', 'Run frozen AMFN Model 3'], BLUE, 'wave')
    f.card(293, 291, 248, 108, 'Reports and history', ['Account-scoped saved results', 'Report views and PDF export', 'Amoeba explains reports locally'], TEAL, 'task')
    f.card(560, 291, 248, 108, 'Amoeba general chat', ['Navigation and research help', 'General messages can use Groq', 'No saved-report data sent'], VIOLET, 'chat')
    f.path('M274 356 H293', arrow=True)
    f.path('M150 399 V420', arrow=True)
    f.path('M417 399 V420', arrow=True)
    f.card(26, 420, 248, 66, 'Private artifact storage', ['Recordings and derived files'], SLATE)
    f.card(293, 420, 248, 66, 'Turso + Gmail', ['Saved results and report notices'], SLATE)
    f.note(529, 'Browser cognitive measures are experimental proxies for the original research inputs.')
    f.save('system-architecture')


if __name__ == '__main__':
    workflow()
    model()
    system()
