//! Podcasts: subscribing, downloads, and the per-show rules.

mod common;

use std::collections::HashSet;
use std::sync::Arc;

use tether_core::db::Db;
use tether_core::podcasts::*;

fn titles(w: &[WantedEpisode]) -> Vec<i64> {
    w.iter().map(|w| w.episode.number.unwrap()).collect()
}

#[tokio::test]
async fn subscribe_download_and_rules() {
    let d = tempfile::tempdir().unwrap();
    let addr = common::serve_podcast("The Long Interview", 7).await;
    let pods = Podcasts::new(Arc::new(Db::open_in_memory().unwrap()), d.path().join("podcasts"));
    let show = pods.subscribe(&format!("http://{addr}/feed.xml"), None).await.unwrap();
    assert_eq!(show.title, "The Long Interview");
    assert_eq!((show.episodes, show.unplayed, show.downloaded), (7, 7, 0));
    assert_eq!(show.rules, Rules::default());
    let eps = pods.episodes(show.id).unwrap();
    assert_eq!(eps[0].number, Some(7), "newest first");
    assert_eq!(eps[0].duration_s, Some(1800));
    assert_eq!(eps[0].mime.as_deref(), Some("audio/mpeg"));

    // Subscribing again is the same show; refreshing finds nothing new.
    assert_eq!(pods.subscribe(&format!("http://{addr}/feed.xml"), None).await.unwrap().id, show.id);
    assert!(pods.refresh(show.id).await.unwrap().is_empty());

    let none = HashSet::new();
    assert_eq!(titles(&pods.wanted_on_device(&none).unwrap()), [7, 6, 5, 4, 3]);
    pods.set_played(eps[0].id, true).unwrap();
    pods.set_pinned(eps[1].id, -1).unwrap();
    let w = pods.wanted_on_device(&none).unwrap();
    assert_eq!(titles(&w), [5, 4, 3, 2], "played and removed-on-Q2 episodes are out; the rule takes older ones");
    assert_eq!(w[0].reason, "Latest 5 unplayed");

    // Keep: a played episode on the Q2 stays.
    let mut r = Rules { played: PlayedRule::Keep, device: DeviceRule::Latest, device_n: 2, ..Rules::default() };
    pods.set_rules(show.id, &r).unwrap();
    let on = HashSet::from([eps[0].id]);
    assert_eq!(titles(&pods.wanted_on_device(&on).unwrap()), [7]);
    r.played = PlayedRule::Remove;
    pods.set_rules(show.id, &r).unwrap();
    assert!(titles(&pods.wanted_on_device(&on).unwrap()).is_empty());

    // Downloads.
    let (mut seen, mut calls) = (0, 0);
    let path = pods
        .download(eps[2].id, &mut |n, _| {
            seen = n;
            calls += 1;
        })
        .await
        .unwrap();
    assert!(calls <= 2, "a quick download reports its first chunk and its end, not every chunk ({calls})");
    assert!(path.starts_with(d.path().join("podcasts")));
    assert_eq!(path.extension().unwrap(), "mp3");
    let e = pods.episode(eps[2].id).unwrap();
    assert_eq!(e.size, Some(seen as i64));
    assert_eq!(e.sha256.as_deref(), Some(tether_core::sha256_file(&path).unwrap().as_str()));
    pods.set_rules(show.id, &Rules { device: DeviceRule::AllDownloaded, ..Rules::default() }).unwrap();
    assert_eq!(titles(&pods.wanted_on_device(&none).unwrap()), [5]);

    // Stream only: a download neither on the Q2 nor wanted goes.
    pods.set_rules(show.id, &Rules { local: LocalRule::StreamOnly, ..Rules::default() }).unwrap();
    let hk = pods.housekeeping(&[], &none, &none).await.unwrap();
    assert_eq!(hk.deleted, [eps[2].id]);
    assert!(!path.exists());

    // Download new: new episodes from a refresh are fetched.
    pods.set_rules(show.id, &Rules::default()).unwrap();
    let hk = pods.housekeeping(&[eps[3].id], &none, &none).await.unwrap();
    assert_eq!(hk.downloaded, [eps[3].id]);

    pods.unsubscribe(show.id).unwrap();
    assert!(pods.shows().unwrap().is_empty());
}
