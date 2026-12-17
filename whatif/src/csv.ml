(* A small reader for comma separated files with quoted fields (RFC 4180).
   A field in double quotes may hold commas, line breaks and doubled quotes.
   The growth table is written by Python's csv module, which quotes exactly
   these cases, so this is all the reader needs. *)

let parse (text : string) : string list list =
  let rows = ref [] and row = ref [] and field = Buffer.create 64 in
  let n = String.length text in
  let end_field () = row := Buffer.contents field :: !row; Buffer.clear field in
  let end_row () = end_field (); rows := List.rev !row :: !rows; row := [] in
  let rec plain i =
    if i >= n then (if Buffer.length field > 0 || !row <> [] then end_row ())
    else match text.[i] with
      | ',' -> end_field (); plain (i + 1)
      | '\n' -> end_row (); plain (i + 1)
      | '\r' -> plain (i + 1)
      | '"' when Buffer.length field = 0 -> quoted (i + 1)
      | c -> Buffer.add_char field c; plain (i + 1)
  and quoted i =
    if i >= n then end_row ()
    else match text.[i] with
      | '"' when i + 1 < n && text.[i + 1] = '"' -> Buffer.add_char field '"'; quoted (i + 2)
      | '"' -> plain (i + 1)
      | c -> Buffer.add_char field c; quoted (i + 1)
  in
  plain 0;
  List.rev !rows

(* Rows as association lists keyed by the header. *)
let records (text : string) : (string * string) list list =
  match parse text with
  | [] -> []
  | header :: body ->
    List.filter_map
      (fun cells -> if List.length cells = List.length header then Some (List.combine header cells) else None)
      body

let read_file path =
  let ic = open_in_bin path in
  let text = really_input_string ic (in_channel_length ic) in
  close_in ic;
  records text
