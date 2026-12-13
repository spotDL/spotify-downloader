---
title: "Add Playlist Date Metadata"
source: "https://chatgpt.com/c/6b1de503-9a00-83eb-b4ff-d219e323f9ac"
model: "gpt-6"
model_slug: "gpt-6"
create_time: "2026-12-13T00:21:24.394Z"
update_time: "2026-12-13T01:24:14.685Z"
exported_at: "2026-12-13T01:25:28.532Z"
author: "ChatGPT"
word_count: 3093
line_count: 839
message_count: 16
---
# Add Playlist Date Metadata

---

## User

How can i add the date a track was added to a playlist to the track metadata with spotdl, what lines in the source code do i have to change

---

## ChatGPT

You can implement this in spotDL by modifying **three source files**:

1. `spotdl/types/playlist.py` - retrieve the Spotify playlist's `added_at` timestamp.
2. `spotdl/types/song.py` - add a new metadata field to the `Song` class.
3. `spotdl/utils/metadata.py` - write the timestamp into the downloaded audio file.

The important distinction is that you want the **date the track was added to the playlist**, not the album release date.

Spotify provides this information in each playlist entry:


It normally looks like:


This is separate from the track's `release_date`. <Cite refs={["turn672916search3","turn713840view0"]}/>

I'll use the current spotDL source structure as a reference below.

## 1. Modify `spotdl/types/song.py`

Find the `Song` dataclass, approximately line 27.

Add a new field at the end of the optional fields:


For example, the end of the dataclass should look like this:


This makes the new property available throughout spotDL.

## 2. Modify `spotdl/types/playlist.py`

Find the `get_metadata()` method.

Inside its loop over playlist tracks, you should find:


A little further down, find the `Song.from_missing_data()` call.

Add this argument inside that call:


For example, near the end:


This retrieves the timestamp directly from Spotify.

**Important:** There is another modification necessary because spotDL sometimes recreates Song objects after retrieving playlist information.

In `spotdl/types/song.py`, find `SongList.from_url()`, around line 288.

Find:


Replace it with:


Otherwise, the new timestamp could disappear when spotDL retrieves the complete song metadata.

<Cite refs={["turn713840view0","turn713840view1"]}/>

## 3. Modify `spotdl/utils/metadata.py`

This is where the actual audio metadata is written.

I recommend using a **custom metadata field called `PLAYLIST_ADDED_AT`** rather than overwriting the standard `DATE` field.

This preserves the original album release date.

### A. Add the MP3 ID3 import

Find the Mutagen imports near the beginning of the file.

Add:


### B. Add the metadata-writing code

Find `embed_metadata()`, around line 153.

Locate the MP3-specific section:


Immediately after that section, add:


This creates a custom ID3 TXXX frame in MP3 files.

### C. Add support for FLAC, OGG and OPUS

For non-MP3 formats, add the following after the basic metadata section (after line 193 in the current source):


This uses a Vorbis comment field.

### D. Add support for M4A (optional)

If you also download M4A files, add this import:


Then add:


This stores the timestamp as a custom Apple-style MP4 metadata atom.

<Cite refs={["turn713840view2","turn672916search0"]}/>

## 4. Expected result

After these modifications, your downloaded files should contain the following metadata:

| Metadata field | Example |
|---|---|
| TITLE | Song name |
| ARTIST | Artist name |
| DATE | Album release date |
| PLAYLIST_ADDED_AT | 2024-08-15T13:42:17Z |

For MP3, you can inspect the new tag using Mutagen:


For FLAC:


---

## 5. One important consideration

The timestamp is associated with a particular playlist entry, not the Spotify track itself.

Therefore:
- The same song can have different `PLAYLIST_ADDED_AT` values in different playlists.
- Downloading a single Spotify track URL will not provide this timestamp.
- Downloading a playlist will provide it, provided Spotify returns `added_at`.
- If a playlist contains duplicate tracks, each entry has its own timestamp.

## 6. My recommendation

I would implement this as a custom field named:


rather than modifying spotDL's existing `DATE` field.

That way, music players and metadata editors can distinguish the album release date from the playlist addition date.

**One question:** Which spotDL version are you using?

You can check with:


If you give me your version, or preferably upload your `spotdl` source folder as a ZIP, I can prepare a precise patch with the exact changes to the files, avoiding compatibility problems with your particular version.

---

## User

I'm using V4.6.0. give me a step by step of every line i need to change and where, tell me also after using the same method how to add a "date_added" argument to the templates to be able to write the date added directly in the filename

---

## ChatGPT

For **spotDL v4.6.0**, we'll implement this in a way that supports both:

1. Saving the Spotify playlist-entry date in the downloaded audio file's metadata as `PLAYLIST_ADDED_AT`.
2. Using `{date_added}` in spotDL's filename templates, for example:


The value will come from Spotify's `added_at` field, not the album release date.

We'll keep the existing `date` template variable untouched, so your album release date continues to work normally.

I recommend storing the full Spotify timestamp internally and formatting it as `YYYY-MM-DD` for the filename.

## Step 1 - Open the correct source folder

First, make sure you're editing the source code for v4.6.0, not a different installed copy.

The files we will modify are:


You can find the official v4.6.0 source at:

<Link url="https://github.com/spotDL/spotify-downloader/tree/v4.6.0" title="spotDL v4.6.0 GitHub source"/>

The instructions below refer to the actual v4.6.0 source files. Line numbers are approximate; use the code snippets to locate the insertion points. <Cite refs={["turn423169view0","turn423169view1","turn423169view2","turn269423view0"]}/>

## Step 2 - Modify `spotdl/types/song.py`

This is where we add the new property to every Song object.

**Find the end of the `Song` dataclass.**

Currently, the last fields are:


Add one line:


Your result should be:


This is the only change needed to the dataclass.

### Preserve the value when spotDL fetches full song metadata

Still in `song.py`, find the `SongList.from_url()` method.

At approximately line 303, you will find:


Replace those two lines with:


**Why is this necessary?**

spotDL initially creates Song objects from playlist entries. It subsequently fetches complete Spotify metadata, creating new Song objects.

Without this modification, `date_added` would be lost during that process.

## Step 3 - Modify `spotdl/types/playlist.py`

This is where we retrieve the actual Spotify date.

Find:


This is inside the loop:


Near the bottom of the `Song.from_missing_data()` call, you currently have:


Change it to:


That's it for `playlist.py`.

Spotify returns `added_at` as an ISO timestamp, for example:


We retain the complete timestamp here. We will format it separately when generating the filename.

## Step 4 - Modify `spotdl/utils/formatter.py`

<badge color="success">Filename template support</badge>

This is the most important modification for your second requirement.

### A. Add the new template variable

At approximately line 39, find:


The list currently contains:


Change this to:


### B. Add the variable to the formats dictionary

Find the function:


Inside it, find:


At the bottom of this dictionary, locate:


Add this line:


The end of the dictionary should now look like this:


The `[:10]` extracts the date without the time.

For example:


becomes:


### C. How to use the new template

You can now use:


For example:


You can also put the date at the beginning:


Or use it as a folder:


If the song wasn't downloaded from a playlist, the field will be empty rather than generating an incorrect date.

<Cite refs={["turn269423view0","turn423169view0","turn423169view1"]}/>

## Step 5 - Modify `spotdl/utils/metadata.py`

<badge color="success">Audio metadata support</badge>

Now we will write the date into the downloaded audio file itself.

We'll support MP3, FLAC, OGG, OPUS and M4A.

### A. Add the MP3 import

At the top of `metadata.py`, find the import block:


Add `TXXX` to the list:


### B. Add the MP3 metadata tag

Find this section, approximately line 231:


Immediately after the `WOAS` line, add:


This writes a custom ID3 tag.

### C. Add FLAC, OGG and OPUS support

Find the following section:


Scroll down to the end of that block. It currently ends with:


Immediately after that line, add:


### D. Add M4A support

At the top of the file, find:


Replace it with:


Now find the M4A section:


Add this after the existing M4A metadata assignments:


Make sure this is indented inside the `elif encoding == "m4a":` block.

### Metadata result

Your downloaded files will now have:

| File format | Metadata field |
|---|---|
| MP3 | `TXXX:PLAYLIST_ADDED_AT` |
| FLAC | `PLAYLIST_ADDED_AT` |
| OGG | `PLAYLIST_ADDED_AT` |
| OPUS | `PLAYLIST_ADDED_AT` |
| M4A | `----:com.apple.iTunes:PLAYLIST_ADDED_AT` |

The album release date remains untouched.

## Step 6 - Test your modifications

Before downloading an entire playlist, test with a small playlist containing two or three tracks.

Run:


Expected filenames:


### Verify the MP3 metadata

Run this Python script:


Expected output:


### Important limitations

- `date_added` is only available when downloading a Spotify playlist that supplies the `added_at` information.
- Individual Spotify track downloads will have an empty `date_added`.
- If Spotify doesn't return a timestamp for an entry, the filename will simply omit the date.
- WAV files are not included in the metadata modifications above. The five formats listed in Step 5 are supported.

---

## Final overview - Files you need to change

| File | Modification |
|---|---|
| `spotdl/types/song.py` | Add `date_added` and preserve it when fetching songs |
| `spotdl/types/playlist.py` | Retrieve Spotify's `added_at` |
| `spotdl/utils/formatter.py` | Register `{date_added}` and format it |
| `spotdl/utils/metadata.py` | Embed `PLAYLIST_ADDED_AT` |

**One final recommendation:** Keep `date_added` as the original ISO timestamp inside the Song object. Only convert it to `YYYY-MM-DD` in `formatter.py`. This gives you the full timestamp in the audio metadata while keeping filenames clean.

You can consult the original implementations here:

- <Link url="https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/types/song.py" title="song.py"/>
- <Link url="https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/types/playlist.py" title="playlist.py"/>
- <Link url="https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/utils/formatter.py" title="formatter.py"/>
- <Link url="https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/utils/metadata.py" title="metadata.py"/>

These are the v4.6.0 files, so you can compare every modification against the original source. <Cite refs={["turn423169view0","turn423169view1","turn423169view2","turn269423view0"]}/>

---

## User

what is song.date_added[:10]? does it output the 10th first character of date_added?

---

## ChatGPT

No! `song.date_added[:10]` extracts the **first 10 characters** of the string, not the 10th character.

In Python, this is called *slicing*.

For example:


Output:


Here's how slicing works:

| Expression | Result |
|---|---|
| `date_added[:4]` | `2024` |
| `date_added[:7]` | `2024-08` |
| `date_added[:10]` | `2024-08-15` |
| `date_added[10:]` | `T13:42:17Z` |
| `date_added[11:19]` | `13:42:17` |

Python uses zero-based indexing, meaning the first character is at position `0`.

So this line:


means:

- If `song.date_added` exists, take its first 10 characters.
- Otherwise, return an empty string.

It's a convenient way to extract the date (`YYYY-MM-DD`) without the time.

---

## User

could i then extract date_added:%Y for example?

---

## ChatGPT

Yes! You can support formatting directives such as:

- `{date_added:%Y}` → `2024`
- `{date_added:%m}` → `08`
- `{date_added:%d}` → `15`
- `{date_added:%Y-%m}` → `2024-08`
- `{date_added:%d/%m/%Y}` → `15/08/2024`

I recommend using Python's `datetime.strptime()` and `strftime()`.

In `spotdl/utils/formatter.py`, add this import at the top:


Then, in `format_query()`, add a helper before the `formats` dictionary:


Then you can use:


However, to support custom formats such as `{date_added:%Y}`, you need to modify the template replacement logic as well.

For example, add this before the existing variable replacement loop:


Now both formats work:


**Important:** Keep `{date_added}` in the existing `VARS` and `formats` dictionary for backwards compatibility.

This gives you a flexible date-formatting system without changing the existing `{date}` variable used for album release dates.

---

## User

is there a way to configure spotdl so that it detects if it is a playlist, album, track etc and applies a specific template? again tell me each time what line to modify

---

## ChatGPT

Yes. You can modify spotDL v4.6.0 to automatically detect whether the input is a **playlist, album, artist or individual track**, and select a different filename template for each type.

For example, you could configure:

| Spotify input | Filename template |
|---|---|
| Playlist | `{list-position} - {artists} - {title} ({date_added:%Y-%m-%d})` |
| Album | `{track-number} - {artists} - {title}` |
| Individual track | `{artists} - {title}` |
| Artist | `{album} - {track-number} - {title}` |

There is one important implementation detail: spotDL downloads songs from collections by converting them into a common list of `Song` objects. We need to preserve the original collection type before that conversion.

The best place to implement this is `spotdl/utils/search.py`, followed by `spotdl/utils/formatter.py`.

This will let you keep one global output template while choosing the appropriate template automatically.

## Step 1 - Add a `source_type` property to `spotdl/types/song.py`

Open:

<Link url="https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/types/song.py" title="song.py - v4.6.0"/>

Find the end of the `Song` dataclass:


Add:


This gives every individual track the default type `track`.

When a song comes from an album, playlist or artist collection, we'll overwrite this value.

## Step 2 - Identify the collection type in `spotdl/utils/search.py`

Open:

<Link url="https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/utils/search.py" title="search.py - v4.6.0"/>

Find the loop around line 283:


A little further down, find:


Add the following line immediately after `song_data = song.json`:


The result should be:


What happens here?

spotDL uses different classes for its collections:

| Input | Detected type |
|---|---|
| Spotify playlist | `playlist` |
| Spotify album | `album` |
| Spotify artist | `artist` |
| Saved collection | `saved` |
| Individual track | `track` |

We use the class name rather than trying to identify the URL again.

This also works with the YouTube Music playlist and album objects that spotDL converts into the same collection structure.

<Cite refs={["turn853265view0","turn853265view2","turn439850view0"]}/>

## Step 3 - Configure your templates in `spotdl/utils/formatter.py`

Open:

<Link url="https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/utils/formatter.py" title="formatter.py - v4.6.0"/>

I recommend defining all your templates in one dictionary. This makes them easy to change later without modifying the formatting logic.

Find:


Immediately after the closing `]` of `VARS`, add:


These are example templates. Change them to whatever folder structure and naming convention you prefer.

**Note:** This assumes you have already implemented `{date_added:%Y-%m-%d}` from our previous modification.

If you haven't, remove `({date_added:%Y-%m-%d})` from the playlist template for now.

## Step 4 - Apply the correct template automatically

Still in `formatter.py`, find:


The function currently has these arguments:


Add one argument at the end:


It should now look like:


Now find this line, around line 301:


Immediately BEFORE it, insert:


The result:


This is where spotDL selects the appropriate template.

For example, if `song.source_type` is `"album"`, it selects:


### One additional modification: preserve the filename fallback

Find the fallback section near line 397:


Add:


The final code becomes:


This ensures that spotDL's emergency filename fallback doesn't get overridden by your custom template again.

## Step 5 - Test the implementation

First, run a playlist:


Expected structure:


Then try an album:


Expected:


Finally, try an individual track:


Expected:


## Step 6 - Your final configuration

<badge color="success">Centralized configuration</badge>

You now have a single dictionary in `formatter.py` controlling all filename templates:


You can change these templates whenever you want without touching the rest of the code.

**Files modified:**

| File | Changes |
|---|---|
| `spotdl/types/song.py` | Add `source_type` |
| `spotdl/utils/search.py` | Detect collection type |
| `spotdl/utils/formatter.py` | Define and select templates |

One final detail: this implementation selects templates per song, so even if you supply multiple URLs in one command (for example, one playlist and one album), each collection can use its own naming convention.

The implementation is based on the actual v4.6.0 source, particularly its collection-to-song conversion and filename-generation functions. <Cite refs={["turn439850view0","turn853265view1","turn470274view0"]}/>

I can also help you extend this to have separate templates for Spotify singles, compilations, EPs and full-length albums, using `song.album_type` rather than treating every album URL identically.

---

## User

what is output-ext?

---

## ChatGPT

`{output-ext}` is a spotDL template variable that represents the **file extension of the downloaded audio file**.

For example:

| Download format | `{output-ext}` |
|---|---|
| MP3 | `mp3` |
| FLAC | `flac` |
| M4A | `m4a` |
| OPUS | `opus` |
| OGG | `ogg` |

So this template:


Produces:


If you download in FLAC instead, it becomes:


**Keep `{output-ext}` in your templates.** It ensures that the filename extension matches the actual audio format selected in spotDL.

---

## User

is there a category "mix"? there was in tiddl.

---

## ChatGPT

Not as a standard Spotify collection category in spotDL v4.6.0.

However, there is an important distinction between **mixes** and **playlists**.

In TIDDL, `mix` can be used as a category for M3U playlist generation. It is not necessarily a separate Spotify object type. <Cite refs={["turn598139search3"]}/>

spotDL v4.6.0 officially handles these collection types:

- `playlist`
- `album`
- `artist`
- `track`
- `saved`

It doesn't expose a separate `mix` collection type in its normal Spotify URL handling. <Cite refs={["turn598139search1","turn598139search6"]}/>

### What I recommend

Since we're already modifying spotDL's template system, we can add a custom `mix` category.

For example:


But we need to establish what you mean by mix first.

**Are you referring to:**

1. Spotify's automatically generated mixes (Daily Mix, Discover Weekly, Release Radar, etc.).
2. TIDDL's `mix` category for organizing downloaded tracks and generating M3U files.
3. Both.

The distinction matters because option 1 requires detecting Spotify's mix source, whereas option 2 only requires adding a custom classification to spotDL.

---

## User

why do we have song.sourcetype or "track" and apply_source_template=false?

---

## ChatGPT

They serve two different purposes in the code we discussed. Both are there to provide sensible fallback behaviour, but neither is strictly required.

## 1. `song.source_type or "track"`

We used this in:


The expression:


means:

- If `song.source_type` contains `"playlist"`, use `"playlist"`.
- If it contains `"album"`, use `"album"`.
- If it contains `"artist"`, use `"artist"`.
- If it is `None` or an empty string, use `"track"`.

In other words, it provides a default category when the source type hasn't been identified.

Then:


looks up the appropriate template. If the category isn't in the dictionary, it uses the original `template` argument.

**Example:**


Results in the album template being selected.

## 2. `apply_source_template=False`

We added this to the `create_file_name()` function:


It controls whether the automatic template selection is applied.

Normally, it is `True`, so spotDL selects the template based on the source type.

However, when a filename is too long, spotDL has a fallback mechanism:


Here, `False` tells spotDL:

**"Don't replace my fallback template with the album or playlist template again. Use the short fallback filename I explicitly provided."**

Without this, spotDL could repeatedly replace its fallback template with your custom template, potentially causing problems with filenames that exceed the length limit.

## 3. My recommendation

I would keep both mechanisms.

| Code | Purpose | Keep? |
|---|---|---|
| `song.source_type or "track"` | Defaults unknown source types to track | Yes |
| `apply_source_template=True` | Enables automatic template selection | Yes |
| `apply_source_template=False` | Prevents template replacement during fallback | Yes |

One additional detail: the standard v4.6.0 formatter doesn't currently have an `apply_source_template` parameter; this is a custom addition from our modifications. <Cite refs={["turn826580search0","turn826580search4"]}/>

**Important correction to our earlier implementation:** The `source_type` detection using `song_list.__class__.__name__.lower()` should be verified against the actual collection classes in your v4.6.0 checkout. Otherwise, a class name such as `AlbumList` could produce `"albumlist"` rather than `"album"`. I recommend normalizing the class name explicitly before using it as a dictionary key.
