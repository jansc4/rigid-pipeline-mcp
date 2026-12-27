# Atrapa formularza: python3 fake_form.py WYNIK.txt
import sys
from PyQt6.QtWidgets import *
a=QApplication(sys.argv); w=QWidget(); w.setWindowTitle("Lista gości"); v=QVBoxLayout(w)
v.addWidget(QLabel("<h2>Lista gości</h2>")); h=QHBoxLayout(); v.addLayout(h)
e=QLineEdit(); b=QPushButton("Dodaj"); c=QPushButton("Wyczyść"); l=QListWidget()
h.addWidget(QLabel("Imię:")); [h.addWidget(x) for x in (e,b,c)]; v.addWidget(l)
def dump(): open(sys.argv[1],"w").write("\n".join(l.item(i).text() for i in range(l.count())))
def add(): l.addItem(e.text()); e.clear(); l.setFocus(); dump()
b.clicked.connect(add); c.clicked.connect(lambda:(l.clear(),dump())); w.resize(700,450); w.show(); l.setFocus(); a.exec()
