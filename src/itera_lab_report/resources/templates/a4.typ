// Parameterized ISO A4 report template adapted under AGPL-3.0 from Template-Laprak OOP.

#let tabhead = rgb("4F81BD")
#let tabband = rgb("DBE5F1")
#let tabline = rgb("95B3D7")

#let lab-report-a4(
  modul: "1",
  judul: "Laporan Praktikum",
  bulan: "BULAN",
  tahun: "2026",
  student: (name: "[REAL DATA: STUDENT_NAME]", nim: "[REAL DATA: STUDENT_NIM]"),
  class-info: (prodi: "Teknik Informatika", matkul: "Pemrograman Berorientasi Objek", kelas: "RA", dosen: "Dosen"),
  assistants: (),
  margin-top: 72.89pt,
  margin-bottom: 72pt,
  margin-left: 72pt,
  margin-right: 72pt,
  body-font: ("Times New Roman", "Liberation Serif", "DejaVu Serif"),
  heading-font: ("Arial", "Liberation Sans", "DejaVu Sans"),
  mono-font: ("DejaVu Sans Mono", "Liberation Mono"),
  body-size: 12pt,
  logo-itera: none,
  body,
) = {
  set document(title: [Laporan Praktikum Pemrograman Berorientasi Objek - Modul #modul], author: student.name)

  // Page 1: Cover
  page(
    paper: "a4",
    margin: 0pt,
    header: none,
    footer: none,
  )[
    #place(top + center, dy: 72.68pt)[#text(font: body-font, size: 16pt, weight: "bold")[LAPORAN PRAKTIKUM]]
    #place(top + center, dy: 101.84pt)[#text(font: body-font, size: 16pt, weight: "bold")[PEMROGRAMAN BERORIENTASI OBJEK]]
    #place(top + center, dy: 154.69pt)[#text(font: body-font, size: 12pt)[MODUL #modul]]
    #place(top + center, dy: 178.56pt)[#text(font: body-font, size: 12pt)[#judul]]
    #if logo-itera != none {
      place(top + left, dx: 229.025pt, dy: 217.747pt)[#image(logo-itera, width: 137.25pt, height: 137.25pt)]
    }
    #place(top + left, dx: 139.15pt, dy: 409.25pt)[
      #block[
        #set text(font: body-font, size: 12pt)
        #set par(leading: 7.92pt)
        Nama : #student.name \
        NIM : #student.nim \
        Program Studi : #class-info.prodi \
        Mata Kuliah : #class-info.matkul \
        Kelas : #class-info.kelas \
        Dosen Pengampu : #class-info.dosen \
        Tim Asisten : \
        #for a in assistants [  #a \ ]
      ]
    ]
    #place(top + center, dy: 631.84pt)[#text(font: body-font, size: 16pt, weight: "bold")[TEKNIK INFORMATIKA]]
    #place(top + center, dy: 661.00pt)[#text(font: body-font, size: 16pt, weight: "bold")[FAKULTAS TEKNOLOGI INDUSTRI]]
    #place(top + center, dy: 690.16pt)[#text(font: body-font, size: 16pt, weight: "bold")[INSTITUT TEKNOLOGI SUMATERA]]
    #place(top + center, dy: 719.32pt)[#text(font: body-font, size: 16pt, weight: "bold")[#bulan #tahun]]
  ]

  set page(
    paper: "a4",
    margin: (top: margin-top, bottom: margin-bottom, left: margin-left, right: margin-right),
    header: context {
      if counter(page).get().first() > 1 {
        place(top + left, dx: 0pt, dy: 37.13pt)[#text(font: heading-font, weight: "bold", size: 9pt)[LAPORAN PRAKTIKUM]]
        place(top + left, dx: 337.37pt, dy: 36.00pt)[#text(font: heading-font, weight: "bold", size: 9pt)[Teknik Informatika ITERA]]
        place(top + left, dx: -36pt, dy: 50.50pt)[#line(length: 510.33pt, stroke: 4.5pt + black)]
      }
    },
    footer: context {
      if counter(page).get().first() > 1 {
        place(top + left, dx: 0pt, dy: 0pt)[#line(length: 451.1pt, stroke: 0.5pt + black)]
        place(top + left, dx: 444.63pt, dy: 2.60pt)[#text(font: heading-font, weight: "bold", size: 10pt)[#counter(page).display("1")]]
      }
    },
  )

  set text(font: body-font, size: body-size, lang: "id")
  set par(leading: 7.93pt, spacing: 7.93pt, justify: false)
  show heading.where(level: 1): it => block(above: 18pt, below: 10pt)[#text(font: body-font, size: 14pt, weight: "bold")[#it.body]]
  show heading.where(level: 2): it => block(above: 14pt, below: 8pt)[#text(font: body-font, size: 12pt, weight: "bold")[#it.body]]
  show raw.where(block: true): set text(font: mono-font, size: 8.5pt)
  show raw.where(block: true): it => block(fill: rgb("f8f9fa"), inset: 9pt, radius: 3pt, stroke: 0.5pt + rgb("d0d7de"), width: 100%, it)
  show raw.where(block: false): it => {
    set text(font: mono-font, size: 0.90em)
    show " ": _ => { sym.wj; box([#sym.space.nobreak]); sym.zws }
    it
  }
  show table: set text(font: body-font, size: 9pt)
  show table: set par(justify: false, leading: 0.55em)
  show table.cell.where(y: 0): it => [#set text(fill: white, weight: "bold"); #it]

  body
}

#let output-figure(image-path, caption, width: 100%, height: auto) = align(center)[
  #figure(caption: caption, supplement: [Gambar], gap: 6pt, image(image-path, width: width, height: height, fit: "contain"))
]

#let comparison-table(columns, caption, ..cells) = align(center)[
  #figure(
    caption: caption,
    supplement: [Tabel],
    gap: 6pt,
    table(
      columns: columns,
      align: (x, y) => if y == 0 { center } else { left },
      fill: (x, y) => if y == 0 { tabhead } else if calc.even(y) { tabband } else { none },
      stroke: 0.5pt + tabline,
      ..cells
    ),
  )
]
