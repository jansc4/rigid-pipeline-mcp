# Atrapa: "rozszerzenie" kopiuje 10 rozdziałów, "Kokoro" udaje generowanie.
# python3 fake_kokoro.py WYNIK.txt SEKUNDY; po Generate zapisuje ok=, n=, of=
import sys,time
from PyQt6.QtWidgets import *
from PyQt6.QtCore import QTimer
LONG=int(sys.argv[2]); a=QApplication(sys.argv); w=QWidget(); w.setWindowTitle("Test"); h=QHBoxLayout(w)
text="\n\n".join(f"Rozdział {r}\n\n"+"\n".join(f"Zdanie {i} rozdziału {r}: zażółć gęślą jaźń." for i in range(1,121)) for r in range(1,11))
L=QVBoxLayout(); L.addWidget(QLabel("<h2>Ekstraktor</h2>")); st=QLabel("Gotowy"); b1=QPushButton("Wybierz 10 rozdziałów"); b2=QPushButton("Kopiuj do schowka"); b2.setEnabled(False)
[L.addWidget(x) for x in (b1,b2,st)]; L.addStretch(); h.addLayout(L)
P=QVBoxLayout(); P.addWidget(QLabel("<h2>Kokoro TTS</h2>")); t=QPlainTextEdit(); t.setPlaceholderText("Wklej lub wpisz tekst do przeczytania…"); g=QPushButton("GENERATE"); s=QLabel("IDLE"); [P.addWidget(x) for x in (t,g,s)]; h.addLayout(P,2)
b1.clicked.connect(lambda:(b2.setEnabled(True),st.setText("Wybrano 10")))
b2.clicked.connect(lambda:(a.clipboard().setText(text),st.setText("Skopiowano")))
def done(ok,n): g.setEnabled(True); s.setText("<h3>DONE ✔ audio.wav</h3>"); open(sys.argv[1],"w").write(f"ok={ok} n={n} of={len(text)}")
def gen(): x=t.toPlainText(); g.setEnabled(False); s.setText("Generating…"); QTimer.singleShot(LONG*1000,lambda:done(x==text,len(x)))
g.clicked.connect(gen); w.resize(1000,600); w.show(); a.exec()
