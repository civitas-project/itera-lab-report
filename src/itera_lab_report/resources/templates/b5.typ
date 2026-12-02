// Parameterized ISO B5 report template adapted under AGPL-3.0 from Template-Laprak.
// Proprietary fonts and institutional PNGs are intentionally NOT bundled; pass staged
// local asset paths and font directories when building official host reports.

#let tabhead = rgb("4F81BD")
#let tabband = rgb("DBE5F1")
#let tabline = rgb("95B3D7")
#let abuabu = rgb("D6D6D6")
#let abubanner = rgb("EAEAEA")
#let abujudul = rgb("959595")
#let abugelap = rgb("808080")

#let lab-report(
  session: 1,
  title: "Laporan Praktikum",
  cover-title: none,
  inner-title: none,
  date: "2026",
  course: (code: "", name: ""),
  student: (name: "[REAL DATA: STUDENT_NAME]", nim: "[REAL DATA: STUDENT_NIM]"),
  class: "RA",
  assistants: (),
  members: (),
  page-width: 176mm,
  page-height: 250mm,
  margin-left: 25.4mm,
  margin-right: 25.4mm,
  margin-top: 25.4mm,
  margin-bottom: 25.4mm,
  body-font: ("Garamond", "Liberation Serif", "DejaVu Serif"),
  heading-font: ("Arial", "Liberation Sans", "DejaVu Sans"),
  banner-font: ("Bernard MT", "Arial", "Liberation Sans"),
  mono-font: ("DejaVu Sans Mono", "Liberation Mono"),
  body-size: 12pt,
  leading-em: 0.75em,
  spacing-em: 0.75em,
  logo-itera: none,
  logo-fti: none,
  logo-if: none,
  body,
) = {
  set document(title: title, author: student.name)

  set page(
    width: page-width,
    height: page-height,
    margin: (
      left: margin-left,
      right: margin-right,
      top: margin-top,
      bottom: margin-bottom,
    ),
    header: context {
      let page-num = here().page()
      if page-num > 1 {
        move(dy: -5.33pt)[
          #block(width: 100%)[
            #set text(font: heading-font, weight: "bold")
            #grid(
              columns: (1fr, auto),
              align: (left + bottom, right + bottom),
              text(size: 7pt, tracking: 0.315em)[LAPORAN PRAKTIKUM],
              text(size: 8.05pt, tracking: -0.0023em)[Teknik Informatika ITERA],
            )
          ]
        ]
        place(top + left, dx: -39.36pt, dy: 48.72pt)[
          #line(length: 429.48pt, stroke: 1.2pt + black)
        ]
        place(top + left, dx: -39.36pt, dy: 51.48pt)[
          #line(length: 429.48pt, stroke: 3.0pt + black)
        ]
      }
    },
    footer: context {
      let page-num = here().page()
      if page-num > 1 {
        place(top + left, dx: 0pt, dy: -0.75pt)[
          #line(length: 100%, stroke: 0.5pt + black)
        ]
        v(8.24pt)
        align(right)[
          #set text(font: heading-font, weight: "bold", size: 8pt)
          #str(page-num - 1)
        ]
      }
    },
  )

  set text(font: body-font, size: body-size, lang: "id", hyphenate: true)
  set par(justify: true, leading: leading-em, spacing: spacing-em, first-line-indent: 0pt)

  show heading.where(level: 1): it => block(
    width: 100%,
    above: 20pt,
    below: 14pt,
    align(center)[
      #set text(font: body-font, size: 18pt, weight: "bold")
      #it.body
    ],
  )
  show heading.where(level: 2): it => block(
    width: 100%,
    above: 16pt,
    below: 8pt,
    align(left)[
      #set text(font: body-font, size: 12pt, weight: "bold")
      #it.body
    ],
  )
  show raw.where(block: true): set text(font: mono-font, size: 8.5pt)
  show raw.where(block: true): it => block(
    width: 100%,
    inset: (x: 0pt, y: 4pt),
    above: 6pt,
    below: 8pt,
    it,
  )
  show raw.where(block: false): it => {
    set text(font: mono-font, size: 0.90em)
    show " ": _ => { sym.wj; box([#sym.space.nobreak]); sym.zws }
    it
  }
  show figure.caption: it => [
    #set text(font: body-font, size: 8pt)
    #it.supplement #context it.counter.display(it.numbering). #it.body
  ]
  show figure.where(kind: table): set figure.caption(position: top)
  set figure(gap: 4pt)
  show table: set text(font: body-font, size: 8pt)
  show table: set par(justify: false, leading: 0.55em)
  show table.cell.where(y: 0): it => [
    #set text(fill: white, weight: "bold")
    #it
  ]
  set list(marker: ([•], [–]), indent: 0pt, body-indent: 6pt, spacing: spacing-em)
  set enum(indent: 0pt, body-indent: 6pt, spacing: spacing-em)

  let c-title = if cover-title != none { cover-title } else { title }
  let i-title = if inner-title != none { inner-title } else { title }

  // Page 1: Outer Cover with legacy geometric anchor coordinates
  place(
    top + left,
    dx: -margin-left,
    dy: -margin-top,
    block(
      width: page-width,
      height: page-height,
      clip: true,
      {
        place(top + left, dx: 49.57pt, dy: 46.01pt, text(font: body-font, size: 14pt)[Laporan Praktikum])
        place(
          top + left,
          dx: 379.80pt,
          dy: 47.96pt,
          rect(width: 70.34pt, height: 80.78pt, fill: abuabu, stroke: none),
        )
        place(
          top + left,
          dx: 379.88pt,
          dy: 51.37pt,
          box(width: 70.34pt, align(center)[#text(font: heading-font, weight: "bold", size: 10pt)[Pertemuan]]),
        )
        place(
          top + left,
          dx: 379.80pt,
          dy: 83.11pt,
          box(
            width: 70.34pt,
            align(center)[#text(font: heading-font, weight: "bold", size: 52pt, fill: white, top-edge: "ascender", bottom-edge: "descender")[#str(session)]],
          ),
        )
        place(top + left, dx: 48.97pt, dy: 149.34pt, text(font: body-font, size: 12.3pt)[#course.code: #course.name])
        place(top + left, dx: 45.56pt, dy: 163.06pt, line(length: 405.39pt, stroke: 0.5pt + black))
        place(top + left, dx: 48.97pt, dy: 171.57pt, text(font: body-font, size: 18.5pt)[Laporan Praktikum/Lab])
        place(
          top + left,
          dx: 15.15pt,
          dy: 237.52pt,
          rect(width: 466.21pt, height: 97.54pt, fill: abubanner, stroke: none),
        )
        place(
          top + left,
          dx: 15.15pt,
          dy: 237.52pt,
          block(
            width: 466.21pt,
            height: 97.54pt,
            inset: (x: 12pt, y: 0pt),
            align(center + horizon)[
              #context {
                let max-w = 466.21pt - 24pt
                let max-h = 74pt
                let base-size = 22pt
                let one-line = measure(text(font: banner-font, size: base-size, weight: "bold", c-title))
                let sz = if one-line.width <= max-w {
                  base-size
                } else {
                  let wrapped = measure(
                    width: max-w,
                    par(leading: 0.48em, justify: false)[
                      #set text(
                        font: banner-font,
                        size: base-size,
                        weight: "bold",
                        top-edge: "bounds",
                        bottom-edge: "bounds",
                      )
                      #c-title
                    ],
                  )
                  if wrapped.height <= max-h and wrapped.width <= max-w {
                    base-size
                  } else {
                    let ratio = calc.min(
                      max-w / calc.max(1pt, wrapped.width),
                      max-h / calc.max(1pt, wrapped.height),
                    )
                    calc.max(14pt, base-size * calc.sqrt(ratio) * 0.96)
                  }
                }
                set text(
                  font: banner-font,
                  size: sz,
                  weight: "bold",
                  fill: rgb("595959"),
                  top-edge: "bounds",
                  bottom-edge: "bounds",
                )
                set par(leading: 0.48em, justify: false)
                c-title
              }
            ],
          ),
        )
        place(
          top + left,
          dx: 0pt,
          dy: 380.63pt,
          block(
            width: 451.15pt,
            align(right)[
              #set text(font: body-font, size: 14pt, weight: "bold")
              #set par(leading: 6.40pt)
              #student.name \
              #class \
              #student.nim
            ],
          ),
        )
        place(
          top + left,
          dx: 0pt,
          dy: 446.29pt,
          block(
            width: 451.15pt,
            align(right)[
              #set text(font: body-font, size: 14pt, weight: "bold")
              #set par(leading: 6.40pt)
              #underline[Tim Asisten] \
              #for a in assistants [
                #a \
              ]
            ],
          ),
        )
        place(
          top + left,
          dx: 0pt,
          dy: 548.04pt,
          block(
            width: 451.15pt,
            align(right)[
              #set text(font: body-font, size: 14pt, weight: "bold")
              #set par(leading: 6.19pt)
              Teknik Informatika \
              Fakultas Teknologi Industri \
              Institut Teknologi Sumatera \
              #date
            ],
          ),
        )
        if logo-itera != none {
          place(top + left, dx: 42.67pt, dy: 584.67pt, image(logo-itera, width: 57.6pt))
        }
        if logo-fti != none {
          place(top + left, dx: 122.67pt, dy: 616.00pt, image(logo-fti, width: 114.3pt))
        }
        if logo-if != none {
          place(top + left, dx: 256.67pt, dy: 612.67pt, image(logo-if, width: 156.9pt))
        }
      },
    ),
  )
  pagebreak()

  // Page 2: Inner Title with adaptive stack
  place(
    top + left,
    dx: -margin-left,
    dy: -margin-top,
    block(
      width: page-width,
      height: page-height,
      clip: true,
      {
        place(
          top + center,
          dy: 140.30pt,
          align(center)[
            #set text(font: body-font, size: 9.4pt, fill: abujudul, tracking: 0.1260em)
            #set par(leading: 10.39pt)
            FAKULTAS TEKNOLOGI INDUSTRI \
            ITERA 2026
          ],
        )
        place(
          top + center,
          dy: 195pt,
          align(center)[
            #stack(
              spacing: 18pt,
              block(width: 357.48pt)[
                #context {
                  let measured = measure(text(font: heading-font, weight: "bold", size: 23.5pt, fill: abujudul, i-title))
                  let scale = calc.min(1, 357.48pt / calc.max(1pt, measured.width))
                  set text(font: heading-font, weight: "bold", size: 23.5pt * scale, fill: abujudul)
                  set par(leading: 0.55em)
                  i-title
                }
              ],
              line(length: 357.48pt, stroke: 1.25pt + abujudul),
            )
          ],
        )
        place(
          top + left,
          dx: 0pt,
          dy: 402.42pt,
          block(
            width: page-width,
            align(center)[
              #set text(font: body-font, size: 9.6pt, weight: "bold")
              #if members.len() > 0 [
                Nama anggota kelompok: \
                #for m in members [ #m \ ]
              ] else [
                Nama Mahasiswa: \
                #student.name (#student.nim)
              ]
            ],
          ),
        )
        place(
          top + center,
          dy: 543.43pt,
          align(center)[
            #set text(font: body-font, size: 9.6pt)
            ITERA Laboratory \
            Program Studi Teknik Informatika \
            Fakultas Teknologi Industri \
            Institut Teknologi Sumatera
          ],
        )
      },
    ),
  )
  pagebreak()

  body
}

#let summary-box(body) = block(
  width: 100%,
  stroke: 0.5pt + tabline,
  inset: (left: 12pt, right: 12pt, top: 12pt, bottom: 14pt),
  [
    #set text(font: ("Arial", "Liberation Sans", "DejaVu Sans"))
    #block(below: 8pt)[#text(size: 11pt, weight: "bold", style: "italic")[Rangkuman praktikum]]
    #block(below: 8pt)[#text(size: 9.5pt, weight: "bold", style: "italic")[Poin-poin utama yang anda ketahui selama praktikum adalah:]]
    #set text(font: ("Garamond", "Liberation Serif", "DejaVu Serif"), size: 8.5pt)
    #set par(justify: true, leading: 5.5pt, first-line-indent: 0pt)
    #set list(
      marker: text(font: ("Arial", "Liberation Sans", "DejaVu Sans"), size: 5pt, baseline: 1pt)[■],
      indent: 2pt,
      body-indent: 6pt,
      spacing: 7pt,
    )
    #body
  ],
)

#let step-figure(image-path, caption, width: 100%, height: auto) = align(center)[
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
