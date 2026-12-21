# Kids' TV rewind

A searchable guide to about 660 cartoons, anime, live-action shows and movies that aired on Cartoon Network, Pogo, Toon Disney/Jetix, Disney XD and Kushi TV in India from 2000 to 2014, with channel runs, audio languages, ratings and where to stream them in India now.

It is a plain static page (`index.html` + `data.json`), served by GitHub Pages. Your marks (nostalgia, watch now, watched, later) are saved in your browser.

## Pictures

Show pictures in `assets/posters/` are small copies (180 by 240 pixels, all the same 3:4 shape) of the lead image of each show's English Wikipedia article. `posters.json` records, for each show, the Wikipedia article and the image's file page, where its author and licence are given; the page links each picture to that file page. Many of these are non-free posters or title cards used on Wikipedia under fair use, and they remain the property of their owners.

To fill in pictures for shows that don't have one yet:

```
pip install pillow
python3 tools/fetch_posters.py
```

Shows still without a picture are listed in `tools/missing.txt`.
