# Fotoansicht: viewport-gerechte Darstellung, Zoom und Scrollen

## Ziel

Die Detailansicht einer `PhotoPage` soll ein Wagtail-Foto innerhalb des
verfügbaren Ansichtsbereichs darstellen. Nutzerinnen und Nutzer können das
Foto stufenweise vergrößern. Wird es dadurch größer als der sichtbare Bereich,
kann der Fotobereich horizontal und vertikal gescrollt werden.

Die Umsetzung verwendet die vorhandenen Wagtail- und Bulma-Bausteine. Es wurden
keine zusätzlichen Pakete, Datenbankfelder oder Migrationen benötigt.

## Betroffene Dateien

| Datei | Aufgabe |
| --- | --- |
| `home/templates/home/photo_page.html` | Zoom-Schaltflächen, barrierefrei benannter Bildbereich und Wagtail-Bildausgabe |
| `beobgrp_site/static/css/beobgrp_site.scss` | Größenbegrenzung, Scrollbereich und Darstellung im Zoomzustand |
| `beobgrp_site/static/js/beobgrp_site.js` | Zoomstufen, Schaltflächenzustand, Größenmessung und Navbar-Verhalten |
| `home/tests/browser/test_public_content.py` | Browserregressionstest für Bildladen, Zoomgrenzen, Überlauf und Zurücksetzen |

Die Änderungen beziehen sich auf die Foto-Detailseite. Die Darstellung anderer
Seitentypen wird von der Zoomsteuerung nicht initialisiert.

## Template und Bedienelemente

In `photo_page.html` wird die Zoomsteuerung nur ausgegeben, wenn
`page.photo` vorhanden ist. Andernfalls zeigt das Template „Kein Foto
verfügbar“ an. Das Bild wird weiterhin mit Wagtails `{% image %}`-Tag und der
Variante `original` ausgegeben.

| Markup | Bedeutung |
| --- | --- |
| `class="photo-page__zoom-controls buttons are-small"` | Gruppiert die Steuerung; `buttons are-small` sind Bulma-Klassen. |
| `role="group" aria-label="Foto-Zoom"` | Kennzeichnet die Schaltflächen als zusammengehörige Gruppe und gibt ihr einen zugänglichen Namen. |
| `data-photo-zoom="out"` / `data-photo-zoom="in"` | Kennzeichnet Verkleinern und Vergrößern für das JavaScript. |
| `data-photo-zoom="reset"` | Setzt auf die Fit-Ansicht zurück. |
| `data-photo-zoom-level` und `aria-live="polite"` | Zeigt die aktuelle Zoomstufe an und meldet Änderungen unterstützenden Technologien. |
| `disabled` | Schaltflächen bleiben zunächst deaktiviert, bis ein gültiges Bild messbar ist. JavaScript aktualisiert danach ihre Zustände. |
| `class="photo-page__viewport"` | Begrenzt den Bildbereich und ist der Scrollcontainer. |
| `tabindex="0"` | Macht den Scrollbereich per Tastatur fokussierbar. |
| `role="region" aria-label="Foto; bei Vergrößerung scrollbar"` | Beschreibt den Bereich für assistive Technologien. |
| `class="photo-page__image"` | Erlaubt CSS und JavaScript, genau dieses Foto anzupassen. |

## Darstellung und Scrollen

Die Regeln in `beobgrp_site.scss` ergänzen die allgemeinen Medienregeln:

| Regel | Wirkung |
| --- | --- |
| `.photo-page__viewport { width: 100%; }` | Der Bereich nutzt die verfügbare Breite seines Elternelements. |
| `max-height: 75vh` | Begrenzt die Höhe auf 75 % der Browser-Viewport-Höhe, damit die Fotoansicht auf hohen wie niedrigen Bildschirmen handhabbar bleibt. |
| `overflow: auto` | Zeigt Scrollleisten nur bei Bedarf; das vergrößerte Foto bleibt erreichbar, wenn es über den Bereich hinausragt. |
| `overscroll-behavior: contain` | Verhindert, dass Scrollen am Rand des Foto-Containers unnötig an einen äußeren Scrollbereich weitergereicht wird. |
| `max-width: 100%; max-height: 75vh; object-fit: contain` | Hält das Foto in der Fit-Ansicht innerhalb der verfügbaren Breite und Höhe, ohne es zu beschneiden. |
| `.photo-page__image.is-zoomed` mit `max-width: none; max-height: none` | Hebt die Fit-Grenzen im Zoomzustand auf, sodass der Scrollcontainer den Überstand anzeigen kann. |

Bulma liefert weiterhin die Button-Grundgestaltung. Das Zoomverhalten selbst
kommt aus den projektspezifischen `photo-page__...`-Regeln und dem JavaScript.

## Zoomlogik

Das Skript wird nach `DOMContentLoaded` ausgeführt. Es registriert in diesem
Handler sowohl das bereits vorhandene Navbar-Burger-Verhalten als auch die
Foto-Steuerung. Wenn auf einer Seite keine passenden Fotoelemente vorhanden
sind, endet nur die Foto-Initialisierung.

Die verfügbaren Zoomstufen sind:

```text
100 %, 125 %, 150 %, 200 %, 250 %, 300 %, 400 %
```

| Logik | Wirkung |
| --- | --- |
| `measureFitAndRender()` | Wartet auf ein geladenes Bild, entfernt vorübergehend Zoomstile und misst die angepasste Fit-Breite. |
| `renderZoom()` | Aktualisiert Prozentanzeige, Zoomklasse, Bildbreite und den deaktivierten Zustand der Schaltflächen. |
| Vergrößern | Wechselt zur nächsten Stufe, höchstens bis 400 %. |
| Verkleinern | Wechselt zur vorherigen Stufe, mindestens bis 100 %. |
| Zurücksetzen | Setzt die Stufe auf 100 % zurück. |
| Rückkehr zur Fit-Ansicht | Entfernt die Zoombreite und setzt die Scrollposition des Viewports auf den Anfang zurück. |
| Bildladen und Fenstergrößenänderung | Lösen eine erneute Messung aus, damit der Zoom von der aktuellen Fit-Größe ausgeht. |

100 % ist absichtlich die kleinste Stufe. Bei 100 % ist „−“ deaktiviert;
„Zurücksetzen“ ist ebenfalls deaktiviert, weil die Ansicht bereits zurückgesetzt
ist. Das ist kein Fehlerzustand.

## Automatisierter Browser-Test

Der Test
`PublicGalleryBrowserTests.test_photo_zoom_controls_scale_and_scroll_image`
in `home/tests/browser/test_public_content.py` erstellt ein kleines
Wagtail-Testsetup mit einem generierten PNG. Er prüft, dass:

- das Bild geladen wurde und die Steuerelemente verfügbar sind;
- „+“ und „−“ die Anzeige zwischen 100 % und 125 % ändern;
- die Anzeige bei 100 % nicht weiter verkleinert werden kann;
- ein vergrößertes Bild bei 200 % horizontal und vertikal über den Viewport
  hinausragt und im Container scrollbar ist;
- 400 % die maximale Stufe ist und „+“ dort deaktiviert wird;
- „Zurücksetzen“ wieder 100 % und den Scrollanfang herstellt.

Der bestehende Test
`PublicGalleryBrowserTests.test_gallery_index_photo_and_video_pages_render_and_navigate`
prüft zusätzlich, dass auf einer PhotoPage ohne Foto kein Zoom-Control
angezeigt wird.

Der Test verwendet dieselbe Playwright- und PostgreSQL-Testumgebung wie die
anderen Website-Browsertests. Details zu Einrichtung und Testdatenbank stehen
in `home/tests/README.md`.

## Manuelle Prüfung und Ergebnis

Die Fotoansicht wurde im Browser sowohl über den Docker-Entwicklungsserver
(Port 8001) als auch lokal mit Django auf Port 8002 geprüft:

1. Eine Foto-Detailseite mit vorhandenem Wagtail-Foto öffnen.
2. Prüfen, dass das Bild in der Fit-Ansicht erscheint und die Anzeige `100 %`
   lautet.
3. „+“ betätigen und prüfen, dass die Anzeige auf `125 %` steigt.
4. „−“ betätigen und prüfen, dass sie wieder auf `100 %` sinkt.
5. Bei größerer Zoomstufe prüfen, dass überstehende Bildbereiche im Viewport
   scrollbar bleiben.
6. „Zurücksetzen“ prüfen und kontrollieren, dass die Fit-Ansicht und der
   Scrollanfang wiederhergestellt werden.

Im lokalen Browser-Test wurde das Bild mit natürlichen Abmessungen von
1080 × 740 Pixeln geladen; der Wechsel von 100 % auf 125 % und zurück auf 100 %
funktionierte. Bei einem separaten Test mit 200 % war der Bildinhalt größer als
der sichtbare Viewport und scrollbar.

Diese Prüfung war eine manuelle Browserprüfung. Sie ist kein Ersatz für
automatisierte Tests in CI.

## Medien und lokaler Testbetrieb

Wagtail speichert Bilddatensätze in der Datenbank, die eigentlichen Bilddateien
liegen jedoch unter `MEDIA_ROOT`. Für die lokale Entwicklungsumgebung waren die
Bilddatensätze vorhanden, die Mediendateien im lokalen `media/`-Ordner fehlten.
Die Dateien wurden einmalig aus dem Docker-Medienvolume in den lokalen Ordner
kopiert. Danach konnte der lokale Django-Server sie unabhängig vom
Docker-Webserver ausliefern:

```bash
./venv/bin/python manage.py runserver 127.0.0.1:8002
```

Der lokale Testpfad war:

```text
http://localhost:8002/fotogalerien/oststernwarte/deutsches-museum/
```

Die Mediendateien werden nicht in den Branch aufgenommen: Der lokale
`media/`-Ordner ist von Git ignoriert. Wer den Branch auf einer anderen
Entwicklungsumgebung testet, benötigt dort ebenfalls die zu den Wagtail-
Bilddatensätzen gehörenden Mediendateien. Die Zoomänderung selbst fügt keine
Bilddateien hinzu.

## Fehler, auf die wir gestoßen sind

### Internal Server Error durch ungültige Template-Syntax

Eine fehlerhafte If-Zeile (`% if page.photo %}` statt `{% if page.photo %}`)
führte dazu, dass Django das nachfolgende `{% else %}` nicht korrekt
interpretieren konnte. Die Seite lieferte deshalb einen Internal Server Error.
Die If-/Else-/Endif-Tags im Template müssen vollständig und korrekt geklammert
sein.

### Zoomschaltflächen blieben deaktiviert

Die Schaltflächen starten absichtlich mit `disabled` und werden erst nach
erfolgreicher Initialisierung aktiviert. Ein `return` außerhalb einer Funktion
war im JavaScript unzulässig und verhinderte, dass das Skript korrekt
ausgeführt wurde. Die Initialisierung und die frühen `return`-Anweisungen
liegen deshalb innerhalb des `DOMContentLoaded`-Handlers. Die Navbar-
Burgerfunktion bleibt im selben Handler erhalten.

### CSS-Regel traf den Zoom-Container nicht

Ein fehlender Punkt vor `photo-page__zoom-controls` machte aus dem vorgesehenen
Klassenselektor einen anderen CSS-Selektor. Korrekt ist
`.photo-page__zoom-controls`. Dieser Fehler betraf das Styling, nicht die
Bilddatei oder die Datenbank.

### Vorhandener Entwicklungsbanner-Stil versehentlich entfernt

Beim Prüfen des SCSS-Diffs fiel auf, dass der bestehende Selektor
`.development-banner` durch die Ergänzung der Zoomregeln entfernt worden war.
Die Regel wurde wiederhergestellt, damit das Banner aus `base.html` weiterhin
seine bisherige Darstellung behält.

### Foto fehlte beim lokalen `runserver`

Die lokale Datenbank enthielt die Wagtail-Bildverweise, aber die dazugehörigen
Dateien lagen nicht im lokalen `media/`-Ordner. Das ist von einem Template-
oder Zoomfehler zu unterscheiden: Eine Datenbankreferenz allein reicht nicht,
wenn die Datei unter `MEDIA_ROOT` fehlt.

### Port bereits belegt

„That port is already in use“ bedeutet, dass ein anderer Prozess den
angeforderten Port belegt. Für den lokalen Test wurde Port 8002 verwendet.
Ein solcher Portkonflikt ist unabhängig von der Fotoansicht.

### Treebeard-Kompatibilitätshinweise

Beim lokalen Start wurden Treebeard-E001-Hinweise angezeigt. Sie betreffen die
Kompatibilität eines Page-Managers und verhinderten den getesteten
Serverstart nicht. Sie waren nicht die Ursache für den fehlenden lokalen
Foto-Upload.

## Weitergabe des Branches

Für die Fotoansicht relevant sind die Template-, SCSS- und JavaScript-
Änderungen in der obigen Dateiliste. Die lokale Kopie des Ordners `media/` und
die PDF-Anleitung unter `.tmp/` sind keine Voraussetzung für die Codeänderung
und sollen nicht versehentlich als Website-Code mitgeteilt werden.
