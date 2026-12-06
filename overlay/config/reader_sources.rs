// A row with a state name identifies the state's legislative corpus. National
// and municipal publishers can still be selected through the source facet.
pub fn entries() -> impl Iterator<Item = (&'static str, &'static str, &'static str)> {
    include_str!("reader-sources.tsv")
        .lines()
        .filter_map(|line| {
            if line.starts_with('#') {
                return None;
            }
            let (source, rest) = line.split_once('\t')?;
            let (state, label) = rest.split_once('\t')?;
            Some((source, state, label))
        })
}

pub fn label(id: &str) -> Option<&'static str> {
    entries().find_map(|(source, _, label)| (source == id).then_some(label))
}
