---
title: "Add Playlist Date Metadata"
source: "https://chatgpt.com/c/6b1de503-9a00-83eb-b4ff-d219e323f9ac"
model: "gpt-6"
model_slug: "gpt-6"
create_time: "2026-12-13T00:21:24.394Z"
update_time: "2026-12-13T02:27:28.472Z"
exported_at: "2026-12-13T02:27:35.669Z"
author: "ChatGPT"
word_count: 8434
line_count: 2292
message_count: 26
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

---

## User

I get PermissionError: [WinError 5] Access is denied using spotdl, how can i access tracks?

---

## ChatGPT

On Windows, `PermissionError: [WinError 5] Access is denied` usually means spotDL is trying to write a downloaded track somewhere Windows doesn't allow it to write.

Since you've been modifying spotDL v4.6.0, there are a few possible causes. **I would first investigate the output directory and filename generation**, rather than changing Windows permissions.

## 1. Check where spotDL is trying to save the tracks

Run:


Replace `YOUR_USERNAME` with your Windows username.

This explicitly directs downloads to your Music folder.

The spotDL default is to save files in the current working directory, which can cause problems if you launch it from a protected directory. <Cite refs={["turn132269search2","turn132269search9"]}/>

## 2. Check whether your custom templates generate invalid paths

Because we added automatic templates, this is particularly important.

For example, your template:


could produce:


Make sure:
- The destination directory exists or can be created.
- The filename doesn't contain Windows-invalid characters.
- You aren't accidentally generating a directory where a file should be.
- You aren't saving inside `C:\Windows`, `C:\Program Files` or another protected directory.

Windows doesn't allow these characters in filenames:


Note that `/` is allowed as a directory separator in your template, but not inside an individual filename component.

## 3. Check whether the file is already being used

If the track already exists, another program might be locking it.

Try:
1. Close Windows Media Player, MusicBee, foobar2000 or other music applications.
2. Check whether the file is open in another application.
3. Try downloading the same playlist into a completely new folder.

## 4. Check Windows Defender

Windows Security can block applications from writing to protected folders.

Go to:

1. Windows Security.
2. Virus & threat protection.
3. Ransomware protection.
4. Controlled folder access.

If it's enabled, check whether Python or your spotDL executable is being blocked.

Only allow the application if you trust the executable and its source.

## 5. Check the exact error location

I need one important detail to identify the actual problem.

Please copy the complete error traceback, especially the last 10-20 lines.

In particular, I'm looking for something like:


The path tells us whether the problem is:

- A protected output folder.
- An existing audio file.
- A directory accidentally being treated as a file.
- A problem in our modified `formatter.py` or `metadata.py`.

**My suspicion is that our custom filename-template modifications may be involved**, especially if this error started after implementing automatic playlist/album templates.

Send me the complete traceback and I can pinpoint which line needs changing rather than having you modify Windows permissions unnecessarily.

---

## User

how do i change the default path at which playlists, albums, tracks are saved?

---

## ChatGPT

Since you're using **spotDL v4.6.0 on Windows**, there are two ways to change the default download location:

1. Change the default output path globally, so every download uses the same root folder.
2. Use your previously implemented automatic templates to create different folders for playlists, albums and individual tracks.

I recommend combining both.

## 1. Find the spotDL configuration file

On Windows, the default configuration file is:


You can open it directly using PowerShell:


If the file doesn't exist, generate it with:


The configuration file supports a global `output` setting. <Cite refs={["turn722854search0","turn722854search1"]}/>

## 2. Change the default output directory

Find this entry in `config.json`:


Change it to:


Now all downloads will be saved under:


You can use either `/` or escaped backslashes (`\\`) in JSON paths.

## 3. Configure different directories for each source type

Because we previously modified `formatter.py` to automatically select templates using `TEMPLATES_BY_TYPE`, you should modify that dictionary rather than relying exclusively on `config.json`.

Open:

`spotdl/utils/formatter.py`

Find:


Replace it with:


This gives you the following folder structure:

<box border radius="lg" padding={3} gap={2}>
  <row align="center" gap={2}>
    <icon name="hard-drive" color="secondary" size="lg"/>
    **D:\Music**
  </row>
  <box padding={{left:4}} gap={2}>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> **Playlists**
    </row>
    <box padding={{left:4}}>
      <row align="center" gap={2}>
        <icon name="folder" color="#D6A343"/> My Playlist
      </row>
      <box padding={{left:4}}>
        <text color="secondary" size="sm">01 - Artist A - Track A (2024-08-15).mp3</text>
        <text color="secondary" size="sm">02 - Artist B - Track B (2024-09-02).mp3</text>
      </box>
    </box>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> **Albums**
    </row>
    <box padding={{left:4}}>
      <text color="secondary" size="sm">Artist A/Album Name/01 - Track A.mp3</text>
    </box>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> **Artists**
    </row>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> **Saved**
    </row>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> **Tracks**
    </row>
  </box>
</box>

You can change `D:/Music/` to any directory you want, for example:


## 4. Important: modify the fallback template too

In `formatter.py`, we previously modified the fallback inside `create_file_name()`.

Find:


Change it to:


This ensures that even when spotDL needs to shorten a filename, it saves it in your chosen directory.

## 5. What about config.json?

You can still configure:


However, because our custom `apply_source_template` implementation replaces the supplied template with the matching entry in `TEMPLATES_BY_TYPE`, the dictionary takes priority whenever automatic template selection is enabled.

Therefore, **put your actual directory paths in `TEMPLATES_BY_TYPE`**.

---

## 6. My recommendation

I would actually make one further improvement: instead of repeating `D:/Music/` five times, define one central variable.

At the top of `formatter.py`, after the imports, add:


Then define your templates like this:


Notice the doubled braces `{{ }}`: these are necessary because Python f-strings interpret single braces as Python expressions.

Now, if you ever want to move your entire music library, you only need to change:


**One important Windows tip:** Make sure the directories are writable and that the drive exists. This also helps avoid the `PermissionError: [WinError 5]` you encountered earlier.

See the <Link url="https://github.com/spotDL/spotify-downloader/blob/v4.6.0/spotdl/utils/formatter.py" title="original v4.6.0 formatter.py"/> for comparison.

---

## User

can't i give a general path in config and then from that point adapt depending on the type?

---

## ChatGPT

Yes! In fact, that's the cleaner solution. You should define **one general output directory in `config.json`**, then let `formatter.py` append the appropriate subfolder depending on the source type.

That way, you never need to hardcode `D:/Music` in your Python code.

## 1. Modify `config.json`

Open:


Set:


Here, `output` is now your base directory.

## 2. Modify `spotdl/utils/formatter.py`

We need to make the formatter interpret the configured path as a root directory and append the source-specific template.

Find the function:


Inside it, find:


Replace it with:


**However, this replacement assumes that `template` is already a directory path.** We need to ensure that the configured output path reaches this function unchanged as the base directory.

## 3. Modify the template dictionary

Keep only relative paths:


The intended output becomes:


## 4. Important implementation detail

I want to flag something before you apply Step 2: spotDL v4.6.0's `output` parameter is a filename template, not necessarily a directory-only setting.

Consequently, the exact way to combine the configuration path with the relative template depends on how `create_file_name()` receives and processes `output` in your checkout.

The safest implementation is to separate the two concepts:

- `output`: base directory from configuration.
- `TEMPLATES_BY_TYPE`: relative filename templates.
- `create_file_name()`: combines them using `Path`.

I would actually prefer to inspect your exact `formatter.py` and the code that calls `create_file_name()` before giving you the final replacement. This avoids breaking spotDL's existing output handling or its filename-length fallback.

**Upload these two files from your v4.6.0 source:**

1. `spotdl/utils/formatter.py`
2. `spotdl/download/downloader.py`

I'll then give you the exact lines to replace so that the general path in `config.json` works with all your automatic templates.

---

## User

here they are

---

## Plugin (api_tool)

"""
[L2] Downloader module, this is where all the downloading pre/post processing happens etc.
"""

[L5] import asyncio
[L6] import datetime
[L7] import json
[L8] import logging
[L9] import re
[L10] import shutil
[L11] import sys
[L12] import traceback
[L13] from argparse import Namespace
[L14] from pathlib import Path
[L15] from typing import Dict, List, Optional, Tuple, Type, Union

[L17] from yt_dlp.postprocessor.modify_chapters import ModifyChaptersPP
[L18] from yt_dlp.postprocessor.sponsorblock import SponsorBlockPP

[L20] from spotdl.download.progress_handler import ProgressHandler
[L21] from spotdl.providers.audio import (
[L22]     AudioProvider,
[L23]     BandCamp,
[L24]     Piped,
[L25]     SoundCloud,
[L26]     YouTube,
[L27]     YouTubeMusic,
)
[L29] from spotdl.providers.lyrics import AzLyrics, Genius, LyricsProvider, MusixMatch, Synced
[L30] from spotdl.types.options import DownloaderOptionalOptions, DownloaderOptions
[L31] from spotdl.types.song import Song
[L32] from spotdl.utils.archive import Archive
[L33] from spotdl.utils.config import (
[L34]     DOWNLOADER_OPTIONS,
[L35]     GlobalConfig,
[L36]     create_settings_type,
[L37]     get_errors_path,
[L38]     get_temp_path,
[L39]     modernize_settings,
)
[L41] from spotdl.utils.ffmpeg import FFmpegError, async_convert, get_ffmpeg_path
[L42] from spotdl.utils.formatter import create_file_name
[L43] from spotdl.utils.lrc import generate_lrc
[L44] from spotdl.utils.m3u import gen_m3u_files
[L45] from spotdl.utils.metadata import MetadataError, embed_metadata
[L46] from spotdl.utils.search import gather_known_songs, reinit_song, songs_from_albums

[L48] __all__ = [
[L49]     "AUDIO_PROVIDERS",
[L50]     "LYRICS_PROVIDERS",
[L51]     "Downloader",
[L52]     "DownloaderError",
[L53]     "SPONSOR_BLOCK_CATEGORIES",
]

[L56] AUDIO_PROVIDERS: Dict[str, Type[AudioProvider]] = {
[L57]     "youtube": YouTube,
[L58]     "youtube-music": YouTubeMusic,
[L59]     "soundcloud": SoundCloud,
[L60]     "bandcamp": BandCamp,
[L61]     "piped": Piped,
}

[L64] LYRICS_PROVIDERS: Dict[str, Type[LyricsProvider]] = {
[L65]     "genius": Genius,
[L66]     "musixmatch": MusixMatch,
[L67]     "azlyrics": AzLyrics,
[L68]     "synced": Synced,
}

[L71] SPONSOR_BLOCK_CATEGORIES = {
[L72]     "sponsor": "Sponsor",
[L73]     "intro": "Intermission/Intro Animation",
[L74]     "outro": "Endcards/Credits",
[L75]     "selfpromo": "Unpaid/Self Promotion",
[L76]     "preview": "Preview/Recap",
[L77]     "filler": "Filler Tangent",
[L78]     "interaction": "Interaction Reminder",
[L79]     "music_offtopic": "Non-Music Section",
}


[L83] logger = logging.getLogger(__name__)


[L86] class DownloaderError(Exception):
    """
[L88]     Base class for all exceptions related to downloaders.
    """


[L92] class Downloader:
    """
[L94]     Downloader class, this is where all the downloading pre/post processing happens etc.
[L95]     It handles the downloading/moving songs, multithreading, metadata embedding etc.
    """

[L98]     def __init__(
        self,
[L100]         settings: Optional[Union[DownloaderOptionalOptions, DownloaderOptions]] = None,
[L101]         loop: Optional[asyncio.AbstractEventLoop] = None,
    ):
        """
[L104]         Initialize the Downloader class.

[L106]         ### Arguments
[L107]         - settings: The settings to use.
[L108]         - loop: The event loop to use.

[L110]         ### Notes
[L111]         - `search-query` uses the same format as `output`.
[L112]         - if `audio_provider` or `lyrics_provider` is a list, then if no match is found,
[L113]             the next provider in the list will be used.
        """

[L116]         if settings is None:
[L117]             settings = {}

[L119]         # Create settings dictionary, fill in missing values with defaults
[L120]         # from spotdl.types.options.DOWNLOADER_OPTIONS
[L121]         self.settings: DownloaderOptions = DownloaderOptions(
[L122]             **create_settings_type(
[L123]                 Namespace(config=False), dict(settings), DOWNLOADER_OPTIONS
[L124]             )  # type: ignore
        )

[L127]         # Handle deprecated values in config file
[L128]         modernize_settings(self.settings)
[L129]         logger.debug("Downloader settings: %s", self.settings)

[L131]         # If no audio providers specified, raise an error
[L132]         if len(self.settings["audio_providers"]) == 0:
[L133]             raise DownloaderError(
[L134]                 "No audio providers specified. Please specify at least one."
            )

[L137]         # If ffmpeg is the default value and it's not installed
[L138]         # try to use the spotdl's ffmpeg
[L139]         self.ffmpeg = self.settings["ffmpeg"]
[L140]         if self.ffmpeg == "ffmpeg" and shutil.which("ffmpeg") is None:
[L141]             ffmpeg_exec = get_ffmpeg_path()
[L142]             if ffmpeg_exec is None:
[L143]                 raise DownloaderError("ffmpeg is not installed")

[L145]             self.ffmpeg = str(ffmpeg_exec.absolute())

[L147]         logger.debug("FFmpeg path: %s", self.ffmpeg)

[L149]         self.loop = loop or (
[L150]             asyncio.new_event_loop()
[L151]             if sys.platform != "win32"
[L152]             else asyncio.ProactorEventLoop()  # type: ignore
        )

[L155]         if loop is None:
[L156]             asyncio.set_event_loop(self.loop)

[L158]         # semaphore is required to limit concurrent asyncio executions
[L159]         self.semaphore = asyncio.Semaphore(self.settings["threads"])

[L161]         self.progress_handler = ProgressHandler(self.settings["simple_tui"])

[L163]         # Gather already present songs
[L164]         self.scan_formats = self.settings["detect_formats"] or [self.settings["format"]]
[L165]         self.known_songs: Dict[str, List[Path]] = {}
[L166]         if self.settings["scan_for_songs"]:
[L167]             logger.info("Scanning for known songs, this might take a while...")
[L168]             for scan_format in self.scan_formats:
[L169]                 logger.debug("Scanning for %s files", scan_format)

[L171]                 found_files = gather_known_songs(self.settings["output"], scan_format)

[L173]                 logger.debug("Found %s %s files", len(found_files), scan_format)

[L175]                 for song_url, song_paths in found_files.items():
[L176]                     known_paths = self.known_songs.get(song_url)
[L177]                     if known_paths is None:
[L178]                         self.known_songs[song_url] = song_paths
                    else:
[L180]                         self.known_songs[song_url].extend(song_paths)

[L182]         logger.debug("Found %s known songs", len(self.known_songs))

[L184]         # Initialize lyrics providers
[L185]         self.lyrics_providers: List[LyricsProvider] = []
[L186]         for lyrics_provider in self.settings["lyrics_providers"]:
[L187]             lyrics_class = LYRICS_PROVIDERS.get(lyrics_provider)
[L188]             if lyrics_class is None:
[L189]                 raise DownloaderError(f"Invalid lyrics provider: {lyrics_provider}")
[L190]             if lyrics_provider == "genius":
[L191]                 access_token = self.settings.get("genius_token")
[L192]                 if not access_token:
[L193]                     raise DownloaderError("Genius token not found in settings")
[L194]                 self.lyrics_providers.append(Genius(access_token))
            else:
[L196]                 self.lyrics_providers.append(lyrics_class())

[L198]         # Initialize audio providers
[L199]         self.audio_providers: List[AudioProvider] = []
[L200]         for audio_provider in self.settings["audio_providers"]:
[L201]             audio_class = AUDIO_PROVIDERS.get(audio_provider)
[L202]             if audio_class is None:
[L203]                 raise DownloaderError(f"Invalid audio provider: {audio_provider}")

[L205]             self.audio_providers.append(
[L206]                 audio_class(
[L207]                     output_format=self.settings["format"],
[L208]                     cookie_file=self.settings["cookie_file"],
[L209]                     search_query=self.settings["search_query"],
[L210]                     filter_results=self.settings["filter_results"],
[L211]                     yt_dlp_args=self.settings["yt_dlp_args"],
                )
            )

[L215]         # Initialize list of errors
[L216]         self.errors: List[str] = []

[L218]         # Initialize proxy server
[L219]         proxy = self.settings["proxy"]
[L220]         proxies = None
[L221]         if proxy:
[L222]             if not re.match(
[L223]                 pattern=r"^(http|https):\/\/(?:(\w+)(?::(\w+))?@)?((?:\d{1,3})(?:\.\d{1,3}){3})(?::(\d{1,5}))?$",  # pylint: disable=C0301
[L224]                 string=proxy,
            ):
[L226]                 raise DownloaderError(f"Invalid proxy server: {proxy}")
[L227]             proxies = {"http": proxy, "https": proxy}
[L228]             logger.info("Setting proxy server: %s", proxy)

[L230]         GlobalConfig.set_parameter("proxies", proxies)

[L232]         # Initialize archive
[L233]         self.url_archive = Archive()
[L234]         if self.settings["archive"]:
[L235]             self.url_archive.load(self.settings["archive"])

[L237]         logger.debug("Archive: %d urls", len(self.url_archive))

[L239]         logger.debug("Downloader initialized")

[L241]     def download_song(self, song: Song) -> Tuple[Song, Optional[Path]]:
        """
[L243]         Download a single song.

[L245]         ### Arguments
[L246]         - song: The song to download.

[L248]         ### Returns
[L249]         - tuple with the song and the path to the downloaded file if successful.
        """

[L252]         self.progress_handler.set_song_count(1)

[L254]         results = self.download_multiple_songs([song])

[L256]         return results[0]

[L258]     def download_multiple_songs(
[L259]         self, songs: List[Song]
[L260]     ) -> List[Tuple[Song, Optional[Path]]]:
        """
[L262]         Download multiple songs to the temp directory.

[L264]         ### Arguments
[L265]         - songs: The songs to download.

[L267]         ### Returns
[L268]         - list of tuples with the song and the path to the downloaded file if successful.
        """

[L271]         if self.settings["fetch_albums"]:
[L272]             albums = set(song.album_id for song in songs if song.album_id is not None)
[L273]             logger.info(
[L274]                 "Fetching %d album%s", len(albums), "s" if len(albums) > 1 else ""
            )

[L277]             songs.extend(songs_from_albums(list(albums)))

[L279]             # Remove duplicates
[L280]             return_obj = {}
[L281]             for song in songs:
[L282]                 return_obj[song.url] = song

[L284]             songs = list(return_obj.values())

[L286]         logger.debug("Downloading %d songs", len(songs))

[L288]         if self.settings["archive"]:
[L289]             songs = [song for song in songs if song.url not in self.url_archive]
[L290]             logger.debug("Filtered %d songs with archive", len(songs))

[L292]         self.progress_handler.set_song_count(len(songs))

[L294]         # Create tasks list
[L295]         tasks = [self.pool_download(song) for song in songs]

[L297]         # Call all task asynchronously, and wait until all are finished
[L298]         results = list(self.loop.run_until_complete(asyncio.gather(*tasks)))

[L300]         # Print errors
[L301]         if self.settings["print_errors"]:
[L302]             for error in self.errors:
[L303]                 logger.error(error)

[L305]         if self.settings["save_errors"]:
[L306]             with open(
[L307]                 self.settings["save_errors"], "a", encoding="utf-8"
[L308]             ) as error_file:
[L309]                 if len(self.errors) > 0:
[L310]                     error_file.write(
[L311]                         f"{datetime.datetime.now().strftime('%Y-%m-%d-%H-%M-%S')}\n"
                    )
[L313]                 for error in self.errors:
[L314]                     error_file.write(f"{error}\n")

[L316]             logger.info("Saved errors to %s", self.settings["save_errors"])

[L318]         # Save archive
[L319]         if self.settings["archive"]:
[L320]             for result in results:
[L321]                 if result[1] or self.settings["add_unavailable"]:
[L322]                     self.url_archive.add(result[0].url)

[L324]             self.url_archive.save(self.settings["archive"])
[L325]             logger.info(
[L326]                 "Saved archive with %d urls to %s",
[L327]                 len(self.url_archive),
[L328]                 self.settings["archive"],
            )

[L331]         # Create m3u playlist
[L332]         if self.settings["m3u"]:
[L333]             song_list = [
                song
[L335]                 for song, path in results
[L336]                 if path or self.settings["add_unavailable"]
            ]

[L339]             gen_m3u_files(
[L340]                 song_list,
[L341]                 self.settings["m3u"],
[L342]                 self.settings["output"],
[L343]                 self.settings["format"],
[L344]                 self.settings["restrict"],
[L345]                 False,
[L346]                 self.settings["detect_formats"],
            )

[L349]         # Save results to a file
[L350]         if self.settings["save_file"]:
[L351]             with open(self.settings["save_file"], "w", encoding="utf-8") as save_file:
[L352]                 json.dump([song.json for song, _ in results], save_file, indent=4)

[L354]             logger.info("Saved results to %s", self.settings["save_file"])

[L356]         return results

[L358]     async def pool_download(self, song: Song) -> Tuple[Song, Optional[Path]]:
        """
[L360]         Run asynchronous task in a pool to make sure that all processes.

[L362]         ### Arguments
[L363]         - song: The song to download.

[L365]         ### Returns
[L366]         - tuple with the song and the path to the downloaded file if successful.

[L368]         ### Notes
[L369]         - This method awaits `self.async_search_and_download` on the event loop,
[L370]             limited by the semaphore.
        """

[L373]         # tasks that cannot acquire semaphore will wait here until it's free
[L374]         # only certain amount of tasks can acquire the semaphore at the same time
[L375]         async with self.semaphore:
[L376]             return await self.async_search_and_download(song)

[L378]     def search(self, song: Song) -> str:
        """
[L380]         Search for a song using all available providers.

[L382]         ### Arguments
[L383]         - song: The song to search for.

[L385]         ### Returns
[L386]         - tuple with download url and audio provider if successful.
        """

[L389]         for audio_provider in self.audio_providers:
[L390]             url = audio_provider.search(song, self.settings["only_verified_results"])
[L391]             if url:
[L392]                 return url

[L394]             logger.debug("%s failed to find %s", audio_provider.name, song.display_name)

[L396]         raise LookupError(f"No results found for song: {song.display_name}")

[L398]     def search_lyrics(self, song: Song) -> Optional[str]:
        """
[L400]         Search for lyrics using all available providers.

[L402]         ### Arguments
[L403]         - song: The song to search for.

[L405]         ### Returns
[L406]         - lyrics if successful else None.
        """

[L409]         for lyrics_provider in self.lyrics_providers:
[L410]             lyrics = lyrics_provider.get_lyrics(song.name, song.artists)
[L411]             if lyrics:
[L412]                 logger.debug(
[L413]                     "Found lyrics for %s on %s", song.display_name, lyrics_provider.name
                )

[L416]                 return lyrics

[L418]             logger.debug(
[L419]                 "%s failed to find lyrics for %s",
[L420]                 lyrics_provider.name,
[L421]                 song.display_name,
            )

[L424]         return None

[L426]     def search_and_download(self, song: Song) -> Tuple[Song, Optional[Path]]:
        """
[L428]         Synchronous wrapper for async_search_and_downl

---

## Plugin (api_tool)

"""
[L2] Module for formatting songs into strings.
[L3] Contains functions to create search queries and song titles
[L4] and file names.
"""

[L7] import copy
[L8] import logging
[L9] import re
[L10] from functools import lru_cache
[L11] from pathlib import Path
[L12] from typing import Any, Dict, List, Optional
[L13] from unicodedata import normalize

[L15] import pykakasi
[L16] from rapidfuzz import fuzz
[L17] from slugify import slugify as py_slugify
[L18] from yt_dlp import parse_options
[L19] from yt_dlp.utils import sanitize_filename

[L21] from spotdl.types.song import Song

[L23] __all__ = [
[L24]     "VARS",
[L25]     "JAP_REGEX",
[L26]     "DISALLOWED_REGEX",
[L27]     "create_song_title",
[L28]     "sanitize_string",
[L29]     "slugify",
[L30]     "format_query",
[L31]     "create_search_query",
[L32]     "create_file_name",
[L33]     "parse_duration",
[L34]     "to_ms",
[L35]     "restrict_filename",
[L36]     "ratio",
[L37]     "smart_split",
[L38]     "create_path_object",
[L39]     "args_to_ytdlp_options",
]

[L42] VARS = [
[L43]     "{title}",
[L44]     "{artists}",
[L45]     "{artist}",
[L46]     "{album}",
[L47]     "{album-artist}",
[L48]     "{genre}",
[L49]     "{disc-number}",
[L50]     "{disc-count}",
[L51]     "{duration}",
[L52]     "{year}",
[L53]     "{original-date}",
[L54]     "{track-number}",
[L55]     "{tracks-count}",
[L56]     "{isrc}",
[L57]     "{track-id}",
[L58]     "{publisher}",
[L59]     "{list-length}",
[L60]     "{list-position}",
[L61]     "{list-name}",
[L62]     "{output-ext}",
[L63]     "date_added",
]

[L66] # Different output templates depending on the Spotify source
[L67] TEMPLATES_BY_TYPE = {
[L68]     "track": "Tracks/{title} . {album} - {artist}.{output-ext}",
[L69] #   "video": "Videos/{title} . {album} - {artist}.{output-ext}",
[L70]     "album": "Albums/{album} {album.date} - {album-artist}/{track-number}.{title} - {album}.{output-ext}",
[L71]     "playlist": "Playlists/{list-name}/{list-position}.{title} . {artists} - {list-title} ({date_added:%Y-%m-%d}).{output-ext}",
[L72] #   "saved": "Saved/{title} . {album} - {artist}.{output-ext}",
}

[L75] KKS = pykakasi.kakasi()

[L77] JAP_REGEX = re.compile(
[L78]     "[\u3000-\u303f\u3040-\u309f\u30a0-\u30ff\uff00-\uff9f\u4e00-\u9faf\u3400-\u4dbf]"
)

[L81] DISALLOWED_REGEX = re.compile(r"[^-a-zA-Z0-9\!\@\$]+")

[L83] logger = logging.getLogger(__name__)


[L86] def create_song_title(song_name: str, song_artists: List[str]) -> str:
    """
[L88]     Create the song title.

[L90]     ### Arguments
[L91]     - song_name: the name of the song
[L92]     - song_artists: the list of artists of the song

[L94]     ### Returns
[L95]     - the song title

[L97]     ### Notes
[L98]     - Example: "Artist1, Artist2 - Song Name"

    """

[L102]     joined_artists = ", ".join(song_artists)
[L103]     if len(song_artists) >= 1:
[L104]         return f"{joined_artists} - {song_name}"

[L106]     return song_name


[L109] def sanitize_string(string: str) -> str:
    """
[L111]     Sanitize the filename to be used in the file system.

[L113]     ### Arguments
[L114]     - string: the string to sanitize

[L116]     ### Returns
[L117]     - the sanitized string
    """

[L120]     output = string

[L122]     # this is windows specific (disallowed chars)
[L123]     output = "".join(char for char in output if char not in "/?\\*|<>")

[L125]     # clean up repeated spaces caused by the removal of these chars
[L126]     output = re.sub(r"\s{2,}", " ", output)

[L128]     # double quotes (") and semi-colons (:) are also disallowed characters but we would
[L129]     # like to retain their equivalents, so they aren't removed in the prior loop
[L130]     output = output.replace('"', "'").replace(":", "-")

[L132]     return output


[L135] @lru_cache()
[L136] def slugify(string: str) -> str:
    """
[L138]     Slugify the string.

[L140]     ### Arguments
[L141]     - string: the string to slugify

[L143]     ### Returns
[L144]     - the slugified string
    """

[L147]     # Replace ambiguous characters
[L148]     if not JAP_REGEX.search(string):
[L149]         # If string doesn't have japanese characters
[L150]         # return early
[L151]         return py_slugify(string, regex_pattern=DISALLOWED_REGEX.pattern)

[L153]     # Workaround for japanese characters
[L154]     # because slugify incorrectly converts them
[L155]     # to latin characters
[L156]     normal_slug = py_slugify(
[L157]         string,
[L158]         regex_pattern=JAP_REGEX.pattern,
    )

[L161]     results = KKS.convert(normal_slug)

[L163]     result = ""
[L164]     for index, item in enumerate(results):
[L165]         result += item["hepburn"]
[L166]         if not (
[L167]             item["kana"] == item["hepburn"]
[L168]             or item["kana"] == item["hepburn"]
            or (
[L170]                 item == results[-1]
[L171]                 or results[index + 1]["kana"] == results[index + 1]["hepburn"]
            )
        ):
[L174]             result += "-"

[L176]     return py_slugify(result, regex_pattern=DISALLOWED_REGEX.pattern)


[L179] def format_query(
[L180]     song: Song,
[L181]     template: str,
[L182]     santitize: bool,
[L183]     file_extension: Optional[str] = None,
[L184]     short: bool = False,
[L185] ) -> str:
    """
[L187]     Replace template variables with the actual values.

[L189]     ### Arguments
[L190]     - song: the song object
[L191]     - template: the template string
[L192]     - santitize: whether to sanitize the string
[L193]     - file_extension: the file extension to use
[L194]     - short: whether to use the short version of the template

[L196]     ### Returns
[L197]     - the formatted string
    """

[L200]     if "{output-ext}" in template and file_extension is None:
[L201]         raise ValueError("file_extension is None, but template contains {output-ext}")

[L203]     for key, val in [
[L204]         ("{list-length}", song.list_length),
[L205]         ("{list-position}", song.list_position),
[L206]         ("{list-name}", song.list_name),
    ]:
[L208]         if not (key in template and val is None):
[L209]             continue

[L211]         logger.warning(
[L212]             "Template contains %s, but it's value is None. Replacing with empty string.",
            key,
        )

[L216]         template = template.replace(key, "")
[L217]         template = template.replace(r"//", r"/")

[L219]     # If template has only {output-ext}, fix it
[L220]     if template in ["/.{output-ext}", ".{output-ext}"]:
[L221]         template = "{artists} - {title}.{output-ext}"

[L223]     # Remove artists from the list that are already in the title
[L224]     if short:
[L225]         artists = [
[L226]             artist
[L227]             for artist in song.artists
[L228]             if slugify(artist) not in slugify(song.name)
        ]

[L231]         # Add the main artist again to the list
[L232]         if len(artists) == 0 or artists[0] != song.artists[0]:
[L233]             artists.insert(0, song.artists[0])
    else:
[L235]         artists = song.artists

[L237]     artists_str = ", ".join(artists)

[L239]     # the code below is valid, song_list is actually checked for None
[L240]     formats = {
[L241]         "{title}": song.name,
[L242]         "{artists}": song.artists[0] if short is True else artists_str,
[L243]         "{artist}": song.artists[0],
[L244]         "{album}": song.album_name,
[L245]         "{album-artist}": song.album_artist,
[L246]         "{genre}": song.genres[0] if song.genres else "",
[L247]         "{disc-number}": song.disc_number,
[L248]         "{disc-count}": song.disc_count,
[L249]         "{duration}": song.duration,
[L250]         "{year}": song.year,
[L251]         "{original-date}": song.date,
[L252]         "{track-number}": f"{int(song.track_number):02d}" if song.track_number else "",
[L253]         "{tracks-count}": song.tracks_count,
[L254]         "{isrc}": song.isrc,
[L255]         "{track-id}": song.song_id,
[L256]         "{publisher}": song.publisher,
[L257]         "{output-ext}": file_extension,
[L258]         "{list-name}": song.list_name,
[L259]         "{list-position}": str(song.list_position).zfill(len(str(song.list_length))),
[L260]         "{list-length}": song.list_length,
[L261]         "{date_added}": song.date_added if song.date_added else "",
    }

[L264]     if santitize:
[L265]         # sanitize the values in formats dict
[L266]         for key, value in formats.items():
[L267]             if value is None:
[L268]                 continue

[L270]             formats[key] = sanitize_string(str(value))

[L272]     # Replace all the keys with the values
[L273]     for key, value in formats.items():
[L274]         template = template.replace(key, str(value))

[L276]     return template


[L279] def create_search_query(
[L280]     song: Song,
[L281]     template: str,
[L282]     santitize: bool,
[L283]     file_extension: Optional[str] = None,
[L284]     short: bool = False,
[L285] ) -> str:
    """
[L287]     Create the search query for the song.

[L289]     ### Arguments
[L290]     - song: the song object
[L291]     - template: the template string
[L292]     - santitize: whether to sanitize the string
[L293]     - file_extension: the file extension to use
[L294]     - short: whether to use the short version of the template

[L296]     ### Returns
[L297]     - the formatted string
    """

[L300]     # If template does not contain any of the keys,
[L301]     # append {artist} - {title} at the beginning of the template
[L302]     if not any(key in template for key in VARS):
[L303]         template = "{artist} - {title}" + template

[L305]     return format_query(song, template, santitize, file_extension, short=short)


[L308] def create_file_name(
[L309]     song: Song,
[L310]     template: str,
[L311]     file_extension: str,
[L312]     restrict: Optional[str] = None,
[L313]     short: bool = False,
[L314]     file_name_length: Optional[int] = None,
[L315]     apply_source_template: bool = True,
[L316] ) -> Path:
    """
[L318]     Create the file name for the song, by replacing template variables with the actual values.

[L320]     ### Arguments
[L321]     - song: the song object
[L322]     - template: the template string
[L323]     - file_extension: the file extension to use
[L324]     - restrict: sanitization to apply to the filename
[L325]     - short: whether to use the short version of the template
[L326]     - file_name_length: the maximum length of the file name

[L328]     ### Returns
[L329]     - the formatted string as a Path object
    """

[L332]     if apply_source_template:
[L333]         source_template = TEMPLATES_BY_TYPE.get(
[L334]             song.source_type or "track",
[L335]             "{artists} - {title}.{output-ext}"
        )

[L338]         template = str(Path(template).parent / source_template)

[L340]     temp_song = copy.deepcopy(song)

[L342]     # If template does not contain any of the keys,
[L343]     # append {artists} - {title}.{output-ext} to it
[L344]     if not any(key in template for key in VARS) and template != "":
[L345]         template += "/{artists} - {title}.{output-ext}"

[L347]     if template == "":
[L348]         template = "{artists} - {title}.{output-ext}"

[L350]     # If template ends with a slash. Does not have a file name with extension
[L351]     # at the end of the template, append {artists} - {title}.{output-ext} to it
[L352]     if template.endswith("/") or template.endswith(r"\\") or template.endswith("\\\\"):
[L353]         template += "/{artists} - {title}.{output-ext}"

[L355]     # If template does not end with {output-ext}, append it to the end of the template
[L356]     if not template.endswith(".{output-ext}"):
[L357]         template += ".{output-ext}"

[L359]     formatted_string = format_query(
[L360]         song=song,
[L361]         template=template,
[L362]         santitize=True,
[L363]         file_extension=file_extension,
[L364]         short=short,
    )

[L367]     file = create_path_object(formatted_string)

[L369]     length_limit = file_name_length or 255

[L371]     # Check if the file name length is greater than the limit
[L372]     if len(file.name) < length_limit:
[L373]         # Restrict the filename if needed
[L374]         if restrict and restrict != "none":
[L375]             return restrict_filename(file, restrict == "strict")

[L377]         return file

[L379]     if short is False:
[L380]         return create_file_name(
            song,
[L382]             template,
[L383]             file_extension,
[L384]             restrict=restrict,
[L385]             short=True,
[L386]             file_name_length=length_limit,
        )

[L389]     non_template_chars = re.findall(r"(?<!{)[^{}]+(?![^{}]*})", template)
[L390]     half_length = int((length_limit * 0.50) - (len("".join(non_template_chars)) / 2))

[L392]     # Path template is already short, but we still can't create a file
[L393]     # so we reduce it even further
[L394]     is_long_artist = len(temp_song.artist) > half_length
[L395]     is_long_title = len(temp_song.name) > half_length

[L397]     path_separator = "/" if "/" in template else "\\"
[L398]     name_template_parts = template.rsplit(path_separator, 1)
[L399]     name_template = (
[L400]         name_template_parts[1]
[L401]         if len(name_template_parts) > 1
[L402]         else name_template_parts[0]
    )

[L405]     if is_long_artist:
[L406]         logger.warning(
[L407]             "%s: Song artist is too long. Using only part of song artist.",
[L408]             temp_song.display_name,
        )

[L411]         temp_song.artist = smart_split(temp_song.artist, half_length, None)
[L412]         temp_song.artists = [temp_song.artist]

[L414]     if is_long_title:
[L415]         logger.warning(
[L416]             "%s: File name is too long. Using only part of the song title.",
[L417]             temp_song.display_name,
        )

[L420]         temp_song.name = smart_split(temp_song.name, half_length, None)

[L422]     new_file = create_path_object(
[L423]         format_query(
[L424]             song=temp_song,
[L425]             template=name_template,
[L426]             santitize=True,
[L427]             file_extension=file_extension,
[L428]             short=short,
        )
    )

[L432]     if len(new_file.name) > length_limit:
[L433]         logger.warning(
[L434]             "File name is still too long. "
[L435]             "Using default file name with shortened artist and title."
        )

[L438]         if template == "{artist} - {title}.{output-ext}":
[L439]             raise ValueError(
[L440]                 "File name is still too long, "
[L441]                 "but the template is already short. "
[L442]                 "Please try other template, "
[L443]                 "increase the file name length limit."
            )

[L446]         return create_file_name(
[L447]             temp_song,
[L448]             "{artist} - {title}.{output-ext}",
[L449]             file_extension,
[L450]             restrict=restrict,
[L451]             short=True,
[L452]             file_name_length=length_limit,
[L453]             apply_source_template=False,
        )

[L456]     return new_file


[L459] def parse_duration(duration: Optional[str]) -> float:
    """
[L461]     Convert string value of time (duration: "25:36:59") to a float value of seconds (92219.0)

[L463]     ### Arguments
[L464]     - duration: the string value of time

[L466]     ### Returns
[L467]     - the float value of seconds
    """

[L470]     if duration is None:
[L471]         return 0.0

    try:
[L474]         # {(1, "s"), (60, "m"), (3600, "h")}
[L475]         mapped_increments = zip([1, 60, 3600], reversed(duration.split(":")))
[L476]         seconds = sum(multiplier * int(time) for multiplier, time in mapped_increments)
[L477]         return float(seconds)

[L479]     # This usually occurs when the wrong string is mistaken for the duration
[L480]     except (ValueError, TypeError, AttributeError):
[L481]         return 0.0


[L484] def to_ms(
[L485]     string: Optional[str] = None, precision: Optional[int] = None, **kwargs
[L486] ) -> float:
    """
[L488]     Convert a string to milliseconds.

[L490]     ### Arguments
[L491]     - string: the string to convert
[L492]     - precision: the number o

---

## ChatGPT

I've inspected both uploaded files. Good news: **you only need to modify `formatter.py` for this change. You do not need to modify `downloader.py`.**

Your `downloader.py` already passes the configured output value to the filename formatter correctly:


This is exactly what we need.

I also found a small bug in your current `formatter.py` modification:


Using `.parent` removes the last component of the configured path. For example, `D:/Music` would become `D:/`, which is not what you want.

Let's correct that and make the configuration work as intended.

## Step 1 - Configure the general output directory

Open your spotDL `config.json` and change:


to:


This will be your single root directory.

You can change it later without touching any Python code.

## Step 2 - Correct `TEMPLATES_BY_TYPE` in `formatter.py`

In your uploaded `formatter.py`, find the section near the beginning:


Replace the entire dictionary with:


I've also corrected two template variables in your original code:

- `{album.date}` is not a supported spotDL variable.
- `{list-title}` is not a supported spotDL variable. Use `{list-name}` instead.

## Step 3 - Correct the automatic template selection

Still in `formatter.py`, find your current code inside `create_file_name()`:


Replace it with:


The important change is:


Instead of:


Now the configured directory is preserved.

For example:


combined with:


produces:


## Step 4 - Fix the filename-length fallback

There is another important detail in your uploaded formatter.

Find this section inside `create_file_name()`:


Add one argument:


It should become:


This prevents the directory and source-specific template from being appended a second time when spotDL shortens a filename.

Keep the other `apply_source_template=False` that you already added to the final fallback.

## Step 5 - Make sure your date formatting works

I noticed something else in your uploaded file: you currently have:


But your playlist template uses:


These are not equivalent. Your current formatter does not understand the `strftime` syntax.

To fix this, make the following changes.

**A. Add an import**

At the top of `formatter.py`, alongside the other imports, add:


**B. Add date formatting**

Inside `format_query()`, find:


Immediately after it, insert:


**C. Remove the old date replacement**

In your `formats` dictionary, remove:


The new code handles both formats:


And also:


---

## Step 6 - Your resulting folder structure

With the changes above, your configuration will be:

<box border radius="lg" padding={3} gap={2}>
  <row align="center" gap={2}>
    <icon name="hard-drive" color="secondary"/>
    **D:\Music**
  </row>
  <box padding={{left:4}} gap={2}>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> Playlists
    </row>
    <box padding={{left:5}}>
      <row align="center" gap={2}>
        <icon name="folder" color="#D6A343"/> My Playlist
      </row>
      <box padding={{left:5}} gap={1}>
        <text color="secondary" size="xs">01 - Track A - Artist A (2024-08-15).mp3</text>
        <text color="secondary" size="xs">02 - Track B - Artist B (2024-09-02).mp3</text>
      </box>
    </box>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> Albums
    </row>
    <box padding={{left:5}}>
      <text color="secondary" size="xs">Artist A/Album Name/01 - Track A.mp3</text>
    </box>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> Artists
    </row>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> Tracks
    </row>
    <row align="center" gap={2}>
      <icon name="folder" color="#D6A343"/> Saved
    </row>
  </box>
</box>

## Step 7 - Do you need to modify `downloader.py`?

<badge color="success">No changes required</badge>

Your existing downloader already:
- Passes the configured output path to `create_file_name()`.
- Creates missing directories using:


- Downloads the track to the generated path.

So leave `downloader.py` unchanged.

<FileCite ref_id="turn1file9"/> <FileCite ref_id="turn1file0"/>

## Final checklist

| File | Action |
|---|---|
| `config.json` | Set `"output": "D:/Music"` |
| `formatter.py` | Correct `Path(template).parent` |
| `formatter.py` | Fix recursive filename fallback |
| `formatter.py` | Add date formatting |
| `downloader.py` | No changes |

**One final warning:** Your current `source_type` values must match the dictionary keys exactly. For example, `"playlist"` must not arrive as `"playlistlist"` or `"albumlist"`. Otherwise, the default template will be selected.

I'd test with one playlist, one album and one individual track before downloading your full library.## Step 7 - Do you need to modify `downloader.py`?

<badge color="success">No changes required</badge>

Your existing downloader already:
- Passes the configured output path to `create_file_name()`.
- Creates missing directories using:


- Downloads the track to the generated path.

So leave `downloader.py` unchanged.

<FileCite ref_id="turn1file9"/> <FileCite ref_id="turn1file0"/>

## Final checklist

| File | Action |
|---|---|
| `config.json` | Set `"output": "D:/Music"` |
| `formatter.py` | Correct `Path(template).parent` |
| `formatter.py` | Fix recursive filename fallback |
| `formatter.py` | Add date formatting |
| `downloader.py` | No changes |

**One final warning:** Your current `source_type` values must match the dictionary keys exactly. For example, `"playlist"` must not arrive as `"playlistlist"` or `"albumlist"`. Otherwise, the default template will be selected.

I'd test with one playlist, one album and one individual track before downloading your full library.
